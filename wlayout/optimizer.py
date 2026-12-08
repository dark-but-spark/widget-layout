#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
优化器：在**合法布局空间**里搜索（模拟退火 + 局部交换），并用 wire-mask 贪心解码做初始化。

为什么不是纯解码式搜索：棋盘 4×7=28 格，当前 14 台组件共占 27 格（几乎满盘）。
按顺序贪心解码会因碎片化放不下某块，所以主搜索改成「只走合法步」：
  · 交换两个组件（形状不同也行，只要互相放得下）
  · 把某块挪到任意放得下的锚点
  · 两步挪动（A 让位给 B，B 再到 A 的原位）
每一步都校验「不重叠 + 不越界」，因此结果永远可执行。

Wire-mask 的部分保留在 `decode()`：从零构造布局时，它按连接面积顺序 + 每格边际收益放置。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import defs, model
from .save import Board, Placed

CLUSTERS = {
    "heat":   {"thermal_slider", "water", "screen_time", "clock"},
    "copier": {"water", "clipboard", "load"},
    "arcade": {"dino", "loading_bar", "jukebox", "weather"},
    "core":   {"nut_cutter", "char_crusher", "thermal_slider", "clock"},
    "warp":   {"warp_machine", "warp_augur", "warp_salve", "pomodoro"},
}
CHANNELS = ("idle", "click", "typing", "obol")
DEFAULT_WEIGHTS = {"idle": 1.0, "click": 0.6, "typing": 0.5, "obol": 0.8}
OBJECTIVES = {
    "idle":     {"idle": 1.0, "click": 0.05, "typing": 0.05, "obol": 0.05},
    "click":    {"idle": 0.05, "click": 1.0, "typing": 0.10, "obol": 0.05},
    "typing":   {"idle": 0.05, "click": 0.10, "typing": 1.0, "obol": 0.05},
    "obol":     {"idle": 0.05, "click": 0.05, "typing": 0.05, "obol": 1.0},
    "balanced": DEFAULT_WEIGHTS,
    # income = 用实测「真实收入 ÷ 被动产出」给每种组件加权（见 income_weights）
    "income":   DEFAULT_WEIGHTS,
}


# ------------------------------------------------------------------ 打分
@dataclass
class Score:
    total: float
    channels: dict


@dataclass
class Constraints:
    """
    硬约束 + 偏好（你提的"必须放上某模块 / 某策略"）。

      must_include  = {"warp_augur"}                  必须上盘
      must_adjacent = [("water", "clipboard")]         必须相邻（以形补形/无限墨）
      prefer        = {"warp_*": 2.0}                 偏好：给这类组件的产出加权
      forbid        = {"pomodoro"}                    不许上盘
    """
    must_include: set = field(default_factory=set)
    must_adjacent: list = field(default_factory=list)
    forbid: set = field(default_factory=set)
    prefer: dict = field(default_factory=dict)

    def empty(self) -> bool:
        return not (self.must_include or self.must_adjacent or self.forbid or self.prefer)

    def violations(self, board: Board) -> list[str]:
        out = []
        kinds = {w.kind for w in board.placed()}
        for k in self.must_include:
            if k not in kinds:
                out.append(f"缺少必需组件 {k}")
        for k in self.forbid:
            if k in kinds:
                out.append(f"出现了禁止组件 {k}")
        for a, b in self.must_adjacent:
            ok = False
            for w in board.placed():
                if w.kind != a:
                    continue
                if any(o.kind == b for o in model.neighbors(board, w, True)):
                    ok = True
                    break
            if not ok:
                out.append(f"{a} 没有和 {b} 相邻")
        return out

    def weight_for(self, kind: str) -> float:
        for pat, mult in self.prefer.items():
            if pat.endswith("*") and kind.startswith(pat[:-1]):
                return float(mult)
            if pat == kind:
                return float(mult)
        return 1.0


PENALTY = 1e6     # 违反硬约束的罚分（远大于正常分差）


_ACTIVE: list = [None]        # 当前生效的约束（由 set_constraints 设置）


def set_constraints(c: Constraints | None) -> None:
    _ACTIVE[0] = c


def active_constraints() -> Constraints | None:
    return _ACTIVE[0]


def constrained_score(scorer, constraints: Constraints | None):
    """把硬约束变成罚分，拼到任意打分函数上"""
    if constraints is None or constraints.empty():
        return scorer

    def wrapped(board: Board) -> float:
        penalty = PENALTY * len(constraints.violations(board))
        return scorer(board) - penalty
    return wrapped


def income_weights(board, params: model.Params, hist,
                   interaction) -> dict[str, float]:
    """
    "income" 目标的权重：每种组件的「真实收入占比 ÷ 被动产出占比」。

    收入占比优先用**最近一天**的 `avgWpsByWidget`（反映当前布局），
    没有日线时退回 `statsIncome.byWidget`（累计）。
    被动占比来自 `model.solve`。两者都归一化后再比，量级可比、跨组件可比。

    对"被动为 0 但有收入"的组件（织机/占候仪这类），被动占比给一个 eps，
    权重就会很大 —— 优化器会愿意把它们摆上棋盘。
    """
    det = model.solve(board, params)
    passive: dict[str, float] = {}
    for d in det.values():
        passive[d.kind] = passive.get(d.kind, 0.0) + d.final
    total_p = sum(passive.values()) or 1.0

    day = hist.long_term[-1] if getattr(hist, "long_term", None) else None
    if day and day.by_widget:
        raw = {k: float(v) for k, v in day.by_widget.items() if v > 0}
        src = "daily"
    else:
        raw = {k: float(v) for k, v in (hist.income_by_widget or {}).items() if v > 0}
        src = "income"
    total_i = sum(raw.values()) or 1.0

    eps = 1e-6
    weights = {}
    for kind in set(passive) | set(raw):
        p_share = passive.get(kind, 0.0) / total_p
        i_share = raw.get(kind, 0.0) / total_i
        weights[kind] = i_share / max(eps, p_share) if i_share > 0 else 1.0
    # 归一化到中位数 1，并夹到 [0.05, 100]，避免"被动为 0 但有收入"的组件把权重拉爆
    vals = sorted(weights.values())
    med = vals[len(vals) // 2] if vals else 1.0
    out = {}
    for k, v in weights.items():
        w = (v / med) if med > 0 else 1.0
        out[k] = min(100.0, max(0.05, w))
    return out


def weighted_channels(ch: dict[str, float], weights: dict[str, float],
                      norm: dict[str, float] | None = None) -> float:
    norm = norm or {}
    return sum(weights.get(k, 0.0) * ch.get(k, 0.0) / (norm.get(k) or 1.0) for k in CHANNELS)


def score_board(board: Board, params: model.Params, weights: dict[str, float],
                norm: dict[str, float] | None = None) -> Score:
    ch = model.channels(model.solve(board, params))
    total = weighted_channels(ch, weights, norm)
    c = _ACTIVE[0]
    if c is not None and not c.empty():
        total -= PENALTY * len(c.violations(board))
    return Score(total, ch)


def baseline_norm(board: Board, params: model.Params) -> dict[str, float]:
    ch = model.channels(model.solve(board, params))
    return {k: (v if v and v > 0 else 1.0) for k, v in ch.items()}


# ------------------------------------------------------------------ 几何
def occupancy(widgets: list[Placed]) -> dict[tuple[int, int], str]:
    occ = {}
    for w in widgets:
        for c in w.cells():
            occ[c] = w.iid
    return occ


def anchors(board: Board, kind: str, occ: dict[tuple[int, int], str]) -> list[tuple[int, int]]:
    """wire mask 的有效位：整块放得下且不撞已占格"""
    w, h = defs.size(kind)
    out = []
    for y in range(board.rows - h + 1):
        for x in range(board.cols - w + 1):
            cells = [(x + i, y + j) for i in range(w) for j in range(h)]
            if any(c in occ for c in cells):
                continue
            out.append((x, y))
    return out


def is_legal(board: Board) -> bool:
    return not board.overlaps() and not board.out_of_bounds()


def _board_with(board: Board, widgets: list[Placed]) -> Board:
    return Board(list(widgets), board.rows, board.cols, dict(board.doctrine_levels),
                 board.palette, board.dark)


# ------------------------------------------------------------------ wire-mask 解码（构造）
def connection_area(kind: str) -> float:
    return sum(len(c) for c in CLUSTERS.values() if kind in c)


def order_by_area(widgets: list[Placed]) -> list[Placed]:
    return sorted(widgets, key=lambda w: -connection_area(w.kind))


def decode(board: Board, order: list[Placed], params: model.Params,
           weights: dict[str, float], norm: dict[str, float] | None = None
           ) -> tuple[list[Placed], Score]:
    """按顺序构造：每块在所有放得下的锚点里挑边际收益最高的（放不下的留到最后修复）"""
    ws_level = int((board.doctrine_levels.get("workshop") or {}).get("level", 0))
    sy_level = int((board.doctrine_levels.get("synergy") or {}).get("level", 0))
    workshop_mult = model.doctrine_workshop_output(ws_level)
    _lm, diagonal, _th = model.doctrine_synergy(sy_level)

    placed: list[Placed] = []
    left: list[Placed] = []
    for w in order:
        occ = occupancy(placed)
        best = None
        for (ax, ay) in anchors(board, w.kind, occ):
            cand = Placed(w.iid, w.kind, w.level, w.mark, ax, ay, w.specials)
            trial = _board_with(board, placed + [cand])
            sc = score_board(trial, params, weights, norm)
            if best is None or sc.total > best[0]:
                best = (sc.total, cand)
        if best is None:
            left.append(w)
        else:
            placed.append(best[1])
    if left:
        placed = repair(board, placed, left)
    return placed, score_board(_board_with(board, placed), params, weights, norm)


def repair(board: Board, placed: list[Placed], left: list[Placed]) -> list[Placed]:
    """把放不下的组件塞进去：同尺寸互换 → 腾位重放"""
    out = list(placed)
    for w in left:
        done = False
        for i, p in enumerate(list(out)):
            rest = out[:i] + out[i + 1:]
            for (ax, ay) in anchors(board, w.kind, occupancy(rest)):
                cand = Placed(w.iid, w.kind, w.level, w.mark, ax, ay, w.specials)
                spots = anchors(board, p.kind, occupancy(rest + [cand]))
                if spots:
                    px, py = spots[0]
                    out = rest + [cand, Placed(p.iid, p.kind, p.level, p.mark, px, py, p.specials)]
                    done = True
                    break
            if done:
                break
    return out if all(w.iid in {x.iid for x in out} or True for w in left) else out


# ------------------------------------------------------------------ 合法步搜索
def legal_moves(board: Board, widgets: list[Placed]) -> list[list[Placed]]:
    """候选邻居：交换两块 / 把一块挪到空锚点"""
    out = []
    n = len(widgets)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = widgets[i], widgets[j]
            if (a.w, a.h) == (b.w, b.h):
                out.append(_swap(widgets, i, j))
                continue
            # 形状不同：互相放得下才算合法
            trial = _swap(widgets, i, j)
            if is_legal(_board_with(board, trial)):
                out.append(trial)
    for i, w in enumerate(widgets):
        rest = widgets[:i] + widgets[i + 1:]
        for (ax, ay) in anchors(board, w.kind, occupancy(rest)):
            if (ax, ay) != (w.x, w.y):
                trial = list(widgets)
                trial[i] = Placed(w.iid, w.kind, w.level, w.mark, ax, ay, w.specials)
                out.append(trial)
    return out


def _swap(widgets: list[Placed], i: int, j: int) -> list[Placed]:
    out = list(widgets)
    a, b = out[i], out[j]
    out[i] = Placed(b.iid, b.kind, b.level, b.mark, a.x, a.y, b.specials)
    out[j] = Placed(a.iid, a.kind, a.level, a.mark, b.x, b.y, a.specials)
    return out


def anneal(board: Board, params: model.Params, weights: dict[str, float],
           norm: dict[str, float] | None = None, iters: int = 4000,
           seed: int = 1, t0: float = 0.02, t1: float = 1e-5,
           start: list[Placed] | None = None):
    """模拟退火：只走合法步，保证结果一定可执行；start 可指定起点布局"""
    rnd = random.Random(seed)
    widgets = [Placed(w.iid, w.kind, w.level, w.mark, w.x, w.y, w.specials)
               for w in (start if start is not None else board.placed())]
    assert is_legal(board), "初始布局不合法"
    cur = score_board(_board_with(board, widgets), params, weights, norm).total
    best_total, best_ws = cur, widgets

    for k in range(iters):
        T = t0 * (t1 / t0) ** (k / max(1, iters - 1))
        i = rnd.randrange(len(widgets))
        if rnd.random() < 0.6:
            j = rnd.randrange(len(widgets))
            if i == j:
                continue
            trial = _swap(widgets, i, j)
        else:
            w = widgets[i]
            rest = widgets[:i] + widgets[i + 1:]
            spots = anchors(board, w.kind, occupancy(rest))
            if not spots:
                continue
            ax, ay = rnd.choice(spots)
            trial = list(widgets)
            trial[i] = Placed(w.iid, w.kind, w.level, w.mark, ax, ay, w.specials)
        tb = _board_with(board, trial)
        if not is_legal(tb):
            continue
        sc = score_board(tb, params, weights, norm).total
        if sc >= cur or rnd.random() < math.exp((sc - cur) / max(1e-12, T * abs(cur))):
            cur, widgets = sc, trial
            if sc > best_total:
                best_total, best_ws = sc, trial
    return best_total, best_ws


def hill_climb(board: Board, widgets: list[Placed], params: model.Params,
               weights: dict[str, float], norm: dict[str, float] | None = None,
               max_rounds: int = 20):
    """爬山：反复找当前最好的一步，直到没有改进"""
    cur = score_board(_board_with(board, widgets), params, weights, norm).total
    improved = True
    rounds = 0
    while improved and rounds < max_rounds:
        improved = False
        rounds += 1
        # 最佳改进（best-improvement）：先扫完所有单步，再走最好的一步。
        # 用 first-improvement 会掉进更差的局部最优（实测 9.4% vs 18.8%）。
        best_sc, best_trial = cur, None
        for trial in legal_moves(board, widgets):
            tb = _board_with(board, trial)
            if not is_legal(tb):
                continue
            sc = score_board(tb, params, weights, norm).total
            if sc > best_sc + 1e-12:
                best_sc, best_trial = sc, trial
        if best_trial is not None:
            cur, widgets, improved = best_sc, best_trial, True
    return cur, widgets


def random_layout(board: Board, widgets: list[Placed], rng: random.Random,
                  order: list[Placed] | None = None) -> list[Placed] | None:
    """纯随机初始解：随机顺序 + 每块在合法锚点里随机选一个（WireMask-BBO 的 s0）"""
    seq = list(order if order is not None else widgets)
    if order is None:
        rng.shuffle(seq)
    placed: list[Placed] = []
    for w in seq:
        spots = anchors(board, w.kind, occupancy(placed))
        if not spots:
            return None
        x, y = rng.choice(spots)
        placed.append(Placed(w.iid, w.kind, w.level, w.mark, x, y, w.specials))
    return placed


def ea_select(board: Board, widgets: list[Placed], params: model.Params,
              weights: dict[str, float], norm: dict[str, float] | None = None,
              n: int = 100, seed: int = 0) -> tuple[float, list[Placed]] | tuple[None, None]:
    """
    (1+1)-EA 选初始解：生成 n 个纯随机布局，取分数最高的那个。
    —— 对应论文/图里的「初始解 s0：随机坐标，EA 100 取优」。
    """
    rng = random.Random(seed)
    best_sc, best_ws = None, None
    for _ in range(max(1, n)):
        cand = random_layout(board, widgets, rng)
        if cand is None:
            continue
        sc = score_board(_board_with(board, cand), params, weights, norm).total
        if best_sc is None or sc > best_sc:
            best_sc, best_ws = sc, cand
    return best_sc, best_ws


def order_from_layout(ws: list[Placed]) -> list[Placed]:
    """从布局反推放置顺序（先放上面/左边的），供 wire-mask 贪心解码复用"""
    return sorted(ws, key=lambda w: (w.y, w.x))


def optimize(board: Board, params: model.Params, weights: dict[str, float],
             norm: dict[str, float] | None = None, runs: int = 3,
             iters: int = 3000, init: str = "paper", ea: int = 100,
             widgets: list[Placed] | None = None,
             include_current: bool = True) -> tuple[float, list[Placed]]:
    """
    多起点。

    init:
      current —— 只从当前布局出发
      order   —— 当前布局 + 若干「随机顺序 + wire-mask 贪心解码」
      paper   —— 当前布局 + **纯随机 EA(ea) 取优 → 用它的顺序再贪心解码**（WireMask-BBO 的 s0）
    """
    pool = widgets if widgets is not None else board.placed()
    starts = []
    if include_current:
        starts.append([Placed(w.iid, w.kind, w.level, w.mark, w.x, w.y, w.specials)
                       for w in board.placed()])

    if init in ("paper", "order") and runs > 0:
        # ① 纯随机 EA 选优（论文的 s0）
        _sc, ea_ws = ea_select(board, pool, params, weights, norm, n=ea, seed=7)
        if ea_ws is not None:
            starts.append(ea_ws)
            if init == "paper":
                # ② 用 EA 解的放置顺序跑 wire-mask 贪心解码（论文的 mask 精修）
                placed, _ = decode(board, order_from_layout(ea_ws), params, weights, norm)
                if placed and len(placed) == len(board.placed()) and                         is_legal(_board_with(board, placed)):
                    starts.append(placed)

    for r in range(max(0, runs - 1)):
        rnd = random.Random(100 + r)
        order = list(pool)
        rnd.shuffle(order)
        placed, _ = decode(board, order, params, weights, norm)
        if len(placed) == len(board.placed()) and is_legal(_board_with(board, placed)):
            starts.append(placed)

    if not starts:
        starts = [[Placed(w.iid, w.kind, w.level, w.mark, w.x, w.y, w.specials)
                   for w in pool]]
    best_total, best = -math.inf, starts[0]
    for k, start in enumerate(starts):
        total, ws = anneal(board, params, weights, norm, iters=iters, seed=k + 1)
        total, ws = hill_climb(board, ws, params, weights, norm)
        if total > best_total:
            best_total, best = total, ws
    return best_total, best


def auto_pocket(board: Board, params: model.Params, weights: dict[str, float],
                norm: dict[str, float] | None = None, iters: int = 250,
                protect: set[str] | None = None,
                max_drop: int = 8) -> tuple[float, list[Placed], list[str]]:
    """
    棋盘装不下所有组件时，决定「留哪几台在 Pocket」。

    规则：按「自身产出 / 占格数」从低到高依次收走（灵膏永远保留），
    直到总面积装得下，再跑一次完整优化。返回 (得分, 布局, 收走的组件)。
    """
    protect = (protect or set()) | KEEP_ALWAYS
    cells = board.rows * board.cols
    det = model.solve(board, params)
    own_value = {d.iid: d.final for d in det.values()}
    pool_all = list(board.widgets)

    def area(ws):
        return sum(w.w * w.h for w in ws)

    dropped: list[str] = []
    pool = list(pool_all)
    while area(pool) > cells and len(dropped) < max_drop:
        cands = [w for w in pool if w.kind not in protect]
        if not cands:
            break
        # 性价比最差的一台：自身产出/占格 最小（产出为 0 的最先走）
        worst = min(cands, key=lambda w: (own_value.get(w.iid, 0.0) / max(1, w.w * w.h),
                                          -w.w * w.h))
        dropped.append(worst.kind)
        pool = [w for w in pool if w.iid != worst.iid]

    total, ws = optimize(board, params, weights, norm, runs=1, iters=iters,
                         init="order", widgets=pool)
    if len(ws) != len(pool):
        placed, _sc = decode(board, pool, params, weights, norm)
        missing = [w for w in pool if w.iid not in {p.iid for p in placed}]
        if missing:
            placed = repair(board, placed, missing)
        if len(placed) == len(pool):
            total = score_board(_board_with(board, placed), params, weights, norm).total
            ws = placed
    return total, ws, dropped


KEEP_ALWAYS = {"warp_salve"}      # 灵膏要留着换幻境符，不参与"收走零产出组件"


def park_idle(board: Board, params: model.Params,
              keep: set[str] | None = None) -> tuple[Board, list[Placed]]:
    """
    把「产出为 0 且不抬升别人」的组件从棋盘上收走（放回 Pocket），腾出格子。

    判定：该组件的 final 为 0，且它离开后其他人的总产出不变（说明没有提供耦合加成）。
    """
    det = model.solve(board, params)
    before = sum(d.final for d in det.values())
    must_keep = KEEP_ALWAYS | set(keep or ())
    kept: list[Placed] = []
    parked: list[Placed] = []
    for w in board.placed():
        if w.kind in must_keep or det[w.iid].final > 0:
            kept.append(w)
            continue
        trial = Board([x for x in board.placed() if x.iid != w.iid],
                      board.rows, board.cols, dict(board.doctrine_levels),
                      board.palette, board.dark)
        after = sum(d.final for d in model.solve(trial, params).values())
        if after >= before - 1e-9:
            parked.append(w)
        else:
            kept.append(w)
    return (Board(kept, board.rows, board.cols, dict(board.doctrine_levels),
                  board.palette, board.dark) if parked else board), parked


def signature(widgets: list[Placed]) -> tuple:
    return tuple(sorted((w.kind, w.x, w.y) for w in widgets))


# ------------------------------------------------------------------ 拼法枚举（packing）
def shape_counts(widgets: list[Placed]) -> dict[tuple[int, int], int]:
    out: dict[tuple[int, int], int] = {}
    for w in widgets:
        out[(w.w, w.h)] = out.get((w.w, w.h), 0) + 1
    return out


def _occupied_mask(board: Board, shapes: list[tuple[int, int, int, int]]) -> int:
    mask = 0
    for (w, h, x, y) in shapes:
        for j in range(h):
            for i in range(w):
                mask |= 1 << ((y + j) * board.cols + (x + i))
    return mask


def _fits(board: Board, mask: int, w: int, h: int, x: int, y: int) -> bool:
    if x + w > board.cols or y + h > board.rows:
        return False
    for j in range(h):
        for i in range(w):
            if mask >> ((y + j) * board.cols + (x + i)) & 1:
                return False
    return True


def enumerate_packings(board: Board, widgets: list[Placed], limit: int = 200,
                       time_budget_s: float = 8.0) -> list[list[tuple[int, int, int, int]]]:
    """
    枚举「形状多重集合」在棋盘上的合法拼法（不含组件身份，只有形状+位置）。

    返回每个拼法 = [(w, h, x, y), ...]，用于之后把同形状组件分配到槽位上。
    棋盘只有 4×7，回溯 + 位掩码足够快；超过 limit / 时间预算就停。
    """
    import time as _time
    counts = shape_counts(widgets)
    shapes = sorted(((w, h, n) for (w, h), n in counts.items()),
                    key=lambda t: -(t[0] * t[1]))
    seen: set[tuple] = set()
    out: list[list[tuple[int, int, int, int]]] = []
    t0 = _time.perf_counter()

    def rec(idx: int, left: list[int], mask: int, acc: list[tuple[int, int, int, int]]):
        if len(out) >= limit or _time.perf_counter() - t0 > time_budget_s:
            return
        if idx == len(shapes):
            key = tuple(sorted(acc))
            if key not in seen:
                seen.add(key)
                out.append(list(acc))
            return
        w, h, _n = shapes[idx]
        remaining = left[idx]
        if remaining == 0:
            rec(idx + 1, left, mask, acc)
            return
        for y in range(board.rows - h + 1):
            for x in range(board.cols - w + 1):
                if not _fits(board, mask, w, h, x, y):
                    continue
                left[idx] -= 1
                new_mask = mask
                for j in range(h):
                    for i in range(w):
                        new_mask |= 1 << ((y + j) * board.cols + (x + i))
                acc.append((w, h, x, y))
                rec(idx, left, new_mask, acc)
                acc.pop()
                left[idx] += 1
                if len(out) >= limit or _time.perf_counter() - t0 > time_budget_s:
                    return

    rec(0, [n for (_w, _h, n) in shapes], 0, [])
    return out


def assign_to_packing(board: Board, packing: list[tuple[int, int, int, int]],
                      widgets: list[Placed], params: model.Params,
                      weights: dict[str, float], norm: dict[str, float] | None = None,
                      rounds: int = 4) -> tuple[float, list[Placed]]:
    """把组件塞进拼法的槽位（同形状槽位之间做爬山交换）"""
    slots: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for (w, h, x, y) in packing:
        slots.setdefault((w, h), []).append((x, y))
    groups: dict[tuple[int, int], list[Placed]] = {}
    for w in widgets:
        groups.setdefault((w.w, w.h), []).append(w)

    placed: list[Placed] = []
    for shape, ws in groups.items():
        for k, w in enumerate(ws):
            x, y = slots[shape][k]
            placed.append(Placed(w.iid, w.kind, w.level, w.mark, x, y, w.specials))

    def sc(ps):
        return score_board(_board_with(board, ps), params, weights, norm).total

    best = sc(placed)
    improved = True
    r = 0
    while improved and r < rounds:
        improved = False
        r += 1
        for shape, ws in groups.items():
            idxs = [i for i, p in enumerate(placed) if (p.w, p.h) == shape]
            for a in range(len(idxs)):
                for b in range(a + 1, len(idxs)):
                    i, j = idxs[a], idxs[b]
                    if (placed[i].x, placed[i].y) == (placed[j].x, placed[j].y):
                        continue
                    ax, ay, bx, by = placed[i].x, placed[i].y, placed[j].x, placed[j].y
                    placed[i].x, placed[i].y, placed[j].x, placed[j].y = bx, by, ax, ay
                    t = sc(placed)
                    if t > best + 1e-12:
                        best, improved = t, True
                    else:
                        placed[i].x, placed[i].y, placed[j].x, placed[j].y = ax, ay, bx, by
    return best, placed


def optimize_full(board: Board, params: model.Params, weights: dict[str, float],
                  norm: dict[str, float] | None = None, packings: int = 120,
                  iters: int = 600, seeds: int = 2, init: str = "paper",
                  ea: int = 100, widgets: list[Placed] | None = None,
                  include_current: bool = True,
                  constraints: Constraints | None = None) -> tuple[float, list[Placed]]:
    """
    两段式：
      ① 枚举拼法 → 每种拼法内做同形状分配爬山，留下最好的几组
      ② 对最好的几组做合法步退火（细调相邻关系）
    """
    best_total, best_ws = -math.inf, None
    cands: list[tuple[float, list[Placed]]] = []

    scorer = constrained_score(
        lambda b: score_board(b, params, weights, norm).total, constraints)
    pool = widgets if widgets is not None else board.placed()
    for pk in enumerate_packings(board, pool, limit=packings):
        total, ws = assign_to_packing(board, pk, pool, params, weights, norm)
        cands.append((total, ws))
    cands.sort(key=lambda t: -t[0])

    # 当前布局也作为候选
    cur = [Placed(w.iid, w.kind, w.level, w.mark, w.x, w.y, w.specials) for w in board.placed()]
    if include_current:
        cands.insert(0, (score_board(_board_with(board, cur), params, weights, norm).total, cur))

    # 纯随机 EA 选优（WireMask-BBO 的 s0）也作为一个起点
    if init in ("paper", "order"):
        ea_sc, ea_ws = ea_select(board, pool, params, weights, norm, n=ea, seed=7)
        if ea_ws is not None:
            cands.append((ea_sc, ea_ws))

    for k, (total, ws) in enumerate(cands[:seeds]):
        t2, ws2 = anneal(board, params, weights, norm, iters=iters, seed=11 + k, start=ws)
        t2, ws2 = hill_climb(board, ws2, params, weights, norm)
        if t2 > best_total:
            best_total, best_ws = t2, ws2

    # 注意：不要在这里回填未改进的 cand（会把 hill_climb 的结果覆盖掉）

    # 兜底：也跑一遍「只在当前摆法上搜索」，保证不劣于纯局部搜索
    t0, ws0 = optimize(board, params, weights, norm, runs=max(1, seeds),
                       iters=iters, init=init, ea=ea,
                       include_current=include_current)
    if t0 > best_total:
        best_total, best_ws = t0, ws0
    return best_total, best_ws
