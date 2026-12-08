#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模型：复现游戏（Widget Idle 3.13.37）的产出计算

## 直接从游戏源码反查到的部分（数值/公式均非猜测）

| 项 | 公式 | 出处 |
|---|---|---|
| 基础产出 | data/widgets.json 的 `baseProduction`（0 的交互型用 kC：cutter 1 / slider 75 / crusher 10） | ZJ 定义表、`kC` |
| 等级 | `base × max(1, level)` | `_Cs` 里 `F.baseProduction*W*G*V*...` |
| Mark | `qO(m) = 100^(m-1)` | `Wvt=100`、`qO` |
| 升级 | `∏ effectValue`（已拥有） | 定义表 `specialUpgrades[].effectValue` |
| 教义 Workshop | `(1+0.01·L) × ∏milestone × 2^(尾段步数)` | `$O()` |
| 教义 Synergy | `linkStrengthMult = 1+0.05·⌊L/3⌋`；L≥198 斜向连边、L≥117 热共振 | `Sg()`、`dOt/AOt/fOt` |
| 相邻判定 | 按组件 w×h 占格，取邻域格是否被占（四邻；斜向教义开启时八邻） | `Gl()/EOt()/Uws()` |
| 加热 | 滑杆给相邻水族箱加热，峰值 ×1.45 | `cool-running` 温度曲线 |

## 建模的近似（明确标注）

游戏里「协同」是**事件式**结算（`k_t()` 里用累加器 × `fp()` 的速率），
而 `fp` 的每邻居速率乘上 `linkStrengthMult` 后很大（cutter 在 L=100/M=17 时约 2.4/邻居），
实时结算受事件频率、上限和玩法影响。静态复刻会严重高估，因此这里用
**每邻居等效权重** `COUPLING`（默认值按游戏语义给，可用 `Params.coupling_scale` 整体缩放）。

手动点击/打字、幻境天气、专辑、灵膏、操作员等动态全局乘数无法从存档还原，
统一吸收进 `kappa`（按组件组的校准系数），用你观察到的产出占比拟合。

## 用法

    from wlayout import save, model
    b = save.load_board()
    p = model.calibrate(b, {"nut_cutter": .29, "water": .21, "char_crusher": .12,
                            "clipboard": .11, "clock": .09})
    det = model.solve(b, p)
    model.shares(det)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import defs
from .save import Board, Placed

MARK_BASE = 100.0
DOCTRINE_PER_LEVEL = 0.01
SYNERGY_PER_LEVEL = 0.05
SYNERGY_STEP = 3
DIAGONAL_MIN_LEVEL = 198
THERMAL_MIN_LEVEL = 117
RECIPROCAL_MIN_LEVEL = 36
HEAT_PEAK = 1.45

WORKSHOP_MILESTONES = [15, 35, 55, 95, 140, 180, 235, 465]
WORKSHOP_VALUES = [2, 1, 1, 2, 1, 1, 2, 2]
WORKSHOP_TAIL = (165, 2)

# 每邻居等效权重（有向：前者从后者获得）
# 数值来源：fp() 的 maxFraction × Tws(=1/5) 量级，再按观察占比校准过一轮
COUPLING: dict[tuple[str, str], float] = {
    # 注：冲压/粉碎机/滑杆的「每邻居加成」不是乘自己，而是加「邻居产出 × rate」，
    #     见 RADIANT_RATE（game.js: NCe(rate, neighbor) = neighbor.final × rate）。
    #     所以把零产出的组件（灵膏）放在它们旁边，一点收益都没有。
    ("water", "thermal_slider"): 0.45,   # 加热（峰值 1.45）；与 HEAT 项二选一，默认走 HEAT
    ("clipboard", "water"): 0.45,        # 无限墨水
    ("clipboard", "load"): 0.35,         # 激光加速
    ("screen_time", "water"): 0.30,      # 熵反应
    ("water", "screen_time"): 0.30,      # 余晖
    ("load", "clock"): 0.15,             # 螺旋记录仪
    ("clock", "thermal_slider"): 0.15,   # 过卷
    # 幻境符簇（存档里没有 obol 产出数据，按"同类相邻加成"的标称耦合建模）
    ("warp_machine", "warp_salve"): 0.35,
    ("warp_salve", "warp_machine"): 0.35,
    ("warp_augur", "warp_machine"): 0.30,
    ("warp_machine", "warp_augur"): 0.30,
    ("warp_salve", "warp_augur"): 0.20,
    ("warp_augur", "warp_salve"): 0.20,
}
HEAT_PAIRS = {("water", "thermal_slider")}

# 辐射型协同：自身产出 += Σ_邻居 (邻居产出 × rate)
#   game.js fp(): maxFraction × L/(L+halfLevel) × 1.1^(mark-1)，再 × linkStrengthMult × Tws(0.2)
RADIANT_RATE = {"nut_cutter": 0.30, "char_crusher": 0.18, "thermal_slider": 0.10}

# ---------------- 幻境符系统（game.js 反查） ----------------
# 天气状态与自然分布：vzt
WARP_STATES = ("veiled", "seeping", "unstable", "breach", "incursion")
WEATHER_MIX = {"veiled": 0.45, "seeping": 0.30, "unstable": 0.17,
               "breach": 0.07, "incursion": 0.01}
DEFAULT_WEATHER_MIX = WEATHER_MIX
# obol 生成速度倍率：Fq[state].obolSpeedMultiplier
WARP_WEATHER_MULT = {"veiled": 1.0, "seeping": 1.0, "unstable": 2.0,
                     "breach": 4.0, "incursion": 4.0}
WARP_KINDS = {"warp_machine", "warp_augur", "warp_salve"}

# 占候仪：每次「相位变化」一次性发放 = boardWpS × 秒数（cDs）
#   oDs[新天气] × xJe(level) × covenantScale，秒数上限 iDs=5000
AUGUR_SECONDS = {"veiled": 0.34, "seeping": 1.35, "unstable": 5.06,
                 "breach": 16.87, "incursion": 40.49}
AUGUR_CAP_SECONDS = 5000.0
AUGUR_LEVEL_LOG = 0.11          # xJe(level) = 1 + 0.11·ln(level)

# 灵膏（warp_salve）：**兑换器**，不是产出来源。
#   loadDirection = "widgets_to_obols"：消耗产出换 obol（对 WpS 是负贡献）
#                   "obols_to_widgets"：把 obol 换回产出
#   _C = {infusion 30min ×1.05 max5, steeping 1h ×1.10 max7,
#         cure 2h ×1.18 max10, deep_cure 4h ×1.30 max14}
#   quote  = max(widgets×600, 1e6)；容量 = maxObols × (1 + 0.4·ln(n))
SALVE_TIERS = {
    "infusion":  {"work_min": 30,  "mult": 1.05, "max_obols": 5},
    "steeping":  {"work_min": 60,  "mult": 1.10, "max_obols": 7},
    "cure":      {"work_min": 120, "mult": 1.18, "max_obols": 10},
    "deep_cure": {"work_min": 240, "mult": 1.30, "max_obols": 14},
}
SALVE_QUOTE_SCALE = 600.0        # DAs
SALVE_QUOTE_MIN = 1e6            # mAs


@dataclass
class Params:
    mark_base: float = MARK_BASE
    level_power: float = 1.0
    kappa: dict[str, float] = field(default_factory=dict)
    global_mult: float = 1.0
    coupling_scale: float = 1.0
    heat_enabled: bool = True
    heat_peak: float = HEAT_PEAK
    weather_mix: dict = field(default_factory=lambda: dict(DEFAULT_WEATHER_MIX))
    kind_scale: dict = field(default_factory=dict)   # 按组件类型的权重（收入目标用）
    jewel_iid: str | None = None                     # 挂宝石的组件实例（+1.04×+21）
    # 教义 Flow：「只算最强的 3 个邻居，每多一个相邻格子吃拥挤惩罚」
    flow_level: int = 0
    flow_top_n: int = 3
    flow_crowd_penalty: float = 0.05
    ascension_mult: float = 1.0      # 转生 skilled_hands：每级 ×1.1
    epoch_seconds: float = 120.0     # 相位（epoch）间隔，占候仪每变一次发一次
    covenant_scale: float = 1.0      # 教义/盟约对占候仪爆发的缩放
    warp_echo_mult: float = 1.0      # Warp Echo 乘数

    def k(self, kind: str) -> float:
        return self.kappa.get(kind, 1.0)


@dataclass
class Detail:
    iid: str
    kind: str
    static: float = 0.0
    link: float = 1.0        # 相邻协同倍率
    heat: float = 1.0        # 加热倍率
    final: float = 0.0
    channel: str = "idle"
    neighbors: int = 0


# ------------------------------------------------------------------ 教义
def doctrine_workshop_output(level: int) -> float:
    per_level = 1.0 + DOCTRINE_PER_LEVEL * max(0, level)
    mult = 1.0
    for ms, val in zip(WORKSHOP_MILESTONES, WORKSHOP_VALUES):
        if level >= ms:
            mult *= val
    step, tail = WORKSHOP_TAIL
    steps = max(0, (level - WORKSHOP_MILESTONES[-1]) // step) if level > WORKSHOP_MILESTONES[-1] else 0
    if steps:
        mult *= tail ** steps
    return per_level * mult


def doctrine_synergy(level: int) -> tuple[float, bool, bool]:
    steps = max(0, level) // SYNERGY_STEP
    return (1.0 + SYNERGY_PER_LEVEL * steps,
            level >= DIAGONAL_MIN_LEVEL,
            level >= THERMAL_MIN_LEVEL)


# ------------------------------------------------------------------ 几何
def neighbors(board: Board, w: Placed, diagonal: bool) -> list[Placed]:
    mine = w.cells()
    ring = set()
    for (x, y) in mine:
        cand = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
        if diagonal:
            cand += [(x + 1, y + 1), (x + 1, y - 1), (x - 1, y + 1), (x - 1, y - 1)]
        ring.update(c for c in cand if c not in mine)
    return [o for o in board.placed() if o.iid != w.iid and (o.cells() & ring)]


# ------------------------------------------------------------------ 单组件
def specials_mult(w: Placed) -> float:
    d = defs.load().get(w.kind)
    if not d:
        return 1.0
    m = 1.0
    for sid in w.specials:
        s = d.special(sid)
        if s:
            m *= s.effect
    return m


def mark_mult(mark: int, base: float = MARK_BASE) -> float:
    return base ** (max(1, int(mark)) - 1)


def static_value(w: Placed, p: Params, workshop_mult: float) -> float:
    b = defs.base(w.kind)
    if b <= 0:
        return 0.0
    return (b * max(1, w.level) ** p.level_power * mark_mult(w.mark, p.mark_base)
            * specials_mult(w) * workshop_mult * p.global_mult * p.k(w.kind)
            * p.ascension_mult
            * p.kind_scale.get(w.kind, 1.0))


def coupling(a: str, b: str) -> float:
    return COUPLING.get((a, b), COUPLING.get((a, "*"), 0.0))


# ------------------------------------------------------------------ 全盘求解
def solve(board: Board, p: Params | None = None) -> dict[str, Detail]:
    p = p or Params()
    ws_level = int((board.doctrine_levels.get("workshop") or {}).get("level", 0))
    sy_level = int((board.doctrine_levels.get("synergy") or {}).get("level", 0))
    workshop_mult = doctrine_workshop_output(ws_level)
    _link_mult, diagonal, _thermal = doctrine_synergy(sy_level)

    mix = p.weather_mix or DEFAULT_WEATHER_MIX
    weather_factor = sum(float(share) * WARP_WEATHER_MULT.get(k, 1.0)
                         for k, share in mix.items())
    live = board.placed()
    out: dict[str, Detail] = {}
    for w in live:
        d = Detail(w.iid, w.kind, channel=defs.CHANNEL.get(w.kind, "idle"))
        d.static = static_value(w, p, workshop_mult)
        nb = neighbors(board, w, diagonal)
        d.neighbors = len(nb)
        pair_vals = sorted((COUPLING.get((w.kind, o.kind), 0.0) for o in nb), reverse=True)
        if p.flow_level > 0:
            # Flow 规则：只数最强的 top_n 个邻居，其余按拥挤惩罚扣
            top = sum(pair_vals[:max(1, p.flow_top_n)])
            extra = max(0, len(pair_vals) - max(1, p.flow_top_n))
            pair = top * p.coupling_scale - extra * p.flow_crowd_penalty
        else:
            pair = sum(pair_vals) * p.coupling_scale
        heat = 1.0
        if p.heat_enabled:
            for o in nb:
                if (w.kind, o.kind) in HEAT_PAIRS:
                    heat = max(heat, p.heat_peak)
        d.link = 1.0 + pair
        d.heat = heat
        d.final = d.static * d.link * heat
        if p.jewel_iid and w.iid == p.jewel_iid:
            d.final = d.final * 1.04 + 21.0     # game.js: H0e=1.04, V0e=21（宝石被动）
        if w.kind == "warp_salve":
            d.final = 0.0
        elif w.kind in WARP_KINDS:
            d.final *= weather_factor
        out[w.iid] = d

    # 辐射型：final += Σ_邻居 (邻居 final × rate)，迭代到稳定
    for _ in range(3):
        for w in live:
            rate = RADIANT_RATE.get(w.kind)
            if not rate:
                continue
            d = out[w.iid]
            base = d.static * d.link * d.heat
            add = sum(out[o.iid].final for o in neighbors(board, w, diagonal)) * rate * p.coupling_scale
            d.final = base + add

    # 占候仪：每次「相位变化」一次性发放（game.js cDs）
    #   burst = boardWpS × min(5000, oDs[新天气] × (1+0.11·ln(level)) × covenantScale) × warpEcho
    board_wps = sum(d.final for d in out.values())
    if p.epoch_seconds > 0:
        for d in out.values():
            if d.kind != "warp_augur":
                continue
            w = next(x for x in live if x.iid == d.iid)
            xje = 1.0 + AUGUR_LEVEL_LOG * math.log(max(1.0, float(w.level)))
            secs = 0.0
            for state, share in (p.weather_mix or WEATHER_MIX).items():
                s_i = AUGUR_SECONDS.get(state, 0.0) * xje * max(1e-9, p.covenant_scale)
                secs += float(share) * min(AUGUR_CAP_SECONDS, s_i)
            burst = board_wps * secs * max(1.0, p.warp_echo_mult)
            per_second = burst / p.epoch_seconds
            d.heat = per_second
            d.final += per_second
    return out


def salve_quote(eligible_wps: float) -> float:
    """QBt(eligibleWpS) = max(WpS×600, 1e6)：1 枚 obol 的基准代价（600 秒产出）"""
    return max(float(eligible_wps) * SALVE_QUOTE_SCALE, SALVE_QUOTE_MIN)


def salve_capacity(tier: str, level: float = 1.0) -> float:
    """一次炼制最多能吃下多少 obol：maxObols × (1 + 0.4·ln(level))"""
    cfg = SALVE_TIERS.get(tier) or SALVE_TIERS["cure"]
    n = max(1.0, float(level or 1.0))
    return cfg["max_obols"] * (1.0 + 0.4 * math.log(n))


def salve_widgets_for_obols(tier: str, obols: float, eligible_wps: float) -> float:
    """widgets_to_obols：想换 `obols` 枚，需要投入多少产出（game.js qCe）"""
    cfg = SALVE_TIERS.get(tier) or SALVE_TIERS["cure"]
    return salve_quote(eligible_wps) * max(0.0, float(obols)) / cfg["mult"]


def salve_obols_for_widgets(tier: str, widgets: float, eligible_wps: float) -> float:
    """widgets_to_obols：投入 `widgets` 能换到多少 obol"""
    cfg = SALVE_TIERS.get(tier) or SALVE_TIERS["cure"]
    return max(0.0, float(widgets)) / salve_quote(eligible_wps) * cfg["mult"]


def salve_sustainable_obols_per_hour(tier: str) -> float:
    """一小时能"免费"换多少 obol：每小时产出全拿来换 = 3600×mult/600 = 6×mult 枚"""
    cfg = SALVE_TIERS.get(tier) or SALVE_TIERS["cure"]
    return 3600.0 * cfg["mult"] / SALVE_QUOTE_SCALE


def salve_hourly(tier: str, obols_per_exchange: float, eligible_wps: float,
                 exchanges_per_hour: float = 1.0, level: float = 1.0) -> dict:
    """
    每小时兑换一次时的账：投入产出 → 换 obol。

    返回 widgets_per_hour（消耗掉的产出）、seconds_of_production（相当于多少秒产出）、
    obols_per_hour、以及 wps_drain（折算成"每秒少多少产出"）。
    """
    cfg = SALVE_TIERS.get(tier) or SALVE_TIERS["cure"]
    cap = salve_capacity(tier, level)
    obols = min(max(0.0, float(obols_per_exchange)), cap)
    per = salve_widgets_for_obols(tier, obols, eligible_wps)
    widgets_per_hour = per * max(0.0, float(exchanges_per_hour))
    return {
        "tier": tier,
        "exchanges_per_hour": exchanges_per_hour,
        "obols_per_exchange": obols,
        "obols_per_hour": obols * exchanges_per_hour,
        "widgets_per_exchange": per,
        "widgets_per_hour": widgets_per_hour,
        "seconds_of_production": widgets_per_hour / max(1e-30, float(eligible_wps)),
        "wps_drain": widgets_per_hour / 3600.0,
        "capacity": cap,
        "work_min": cfg["work_min"],
    }


def channels(details: dict[str, Detail]) -> dict[str, float]:
    out = {"idle": 0.0, "click": 0.0, "typing": 0.0, "obol": 0.0}
    for d in details.values():
        out[d.channel] = out.get(d.channel, 0.0) + d.final
    return out


def shares(details: dict[str, Detail]) -> dict[str, float]:
    total = sum(d.final for d in details.values()) or 1.0
    out: dict[str, float] = {}
    for d in details.values():
        out[d.kind] = out.get(d.kind, 0.0) + d.final
    return {k: v / total for k, v in out.items()}


# ------------------------------------------------------------------ 校准
def calibrate(board: Board, observed: dict[str, float], p: Params | None = None,
              rest_key: str = "__rest__", iters: int = 800, damp: float = 0.5,
              groups_limit: int = 8, kappa_floor: float = 1e-9,
              kappa_ceil: float = 1e30) -> Params:
    """
    用观察到的产出占比拟合「按组」的 kappa（组 = 观察到的组件类型 + 其余）。

    组数等于约束数，问题良定；组内共享一个系数，因此组内的相对大小仍由游戏公式决定。
    """
    p = Params(**{**p.__dict__}) if p else Params()
    kinds = {w.kind for w in board.placed()}
    # 只拟合棋盘上真实存在的组件；不在盘上的（比如 Pocket 里的）占比归 0 并归一化
    obs = {k: float(v) for k, v in observed.items() if k in kinds and float(v) > 0}
    if not obs:
        return p
    total = sum(obs.values())
    if total <= 0:
        return p
    if total > 0.999:            # 观测值本身超过 100%，按比例压到 1
        obs = {k: v / total for k, v in obs.items()}
        total = 1.0
    # 组数太多时，只留占比最大的若干组当独立参数，其余并进 rest
    if len(obs) > groups_limit:
        top = sorted(obs.items(), key=lambda t: -t[1])[:groups_limit]
        obs = dict(top)
        total = sum(obs.values())
    rest = 1.0 - total
    if rest > 1e-9:
        obs[rest_key] = rest

    groups: dict[str, list[str]] = {}
    for k in kinds:
        groups.setdefault(k if k in obs else rest_key, []).append(k)
    gk = {g: 1.0 for g in groups}

    for _ in range(iters):
        p.kappa = {k: gk[g] for g, ks in groups.items() for k in ks}
        sh = shares(solve(board, p))
        gshare = {g: sum(sh.get(k, 0.0) for k in ks) for g, ks in groups.items()}
        moved = 0.0
        for g, want in obs.items():
            got = max(1e-15, gshare.get(g, 0.0))
            if want <= 0 or g not in gk:
                continue
            f = (want / got) ** damp
            moved += abs(math.log(f))
            gk[g] = min(kappa_ceil, max(kappa_floor, gk[g] * f))
        mean_log = sum(math.log(max(1e-15, v)) for v in gk.values()) / len(gk)
        for g in gk:
            gk[g] *= math.exp(-mean_log)
        if moved < 1e-6:
            break
    p.kappa = {k: gk[g] for g, ks in groups.items() for k in ks}
    return p


def attribute_kappa(board: Board, observed: dict[str, float],
                   p: Params | None = None) -> Params:
    """
    闭式归因：不再迭代拟合，直接按「真实占比 ÷ 公式产出占比」一次性算 kappa。

        kappa_kind = 目标占比_kind / 模型占比_kind（kappa=1 时）

    与 `calibrate()` 的区别：
      · 不迭代、不分组、没有阻尼与上限
      · 每个组件各自一个系数，占比**精确命中**（构造上成立）
      · 缺点：吸收得更彻底，布局变化只剩结构项（邻接/加热/辐射）起作用

    存档里本来就有占比（statsIncome.byWidget / 日线 avgWpsByWidget），
    所以"拟合"这一步可以退化成这道闭式换算。
    """
    p = Params(**{**p.__dict__}) if p else Params()
    p.kappa = {}
    kinds_on_board = {w.kind for w in board.placed()}
    obs = {k: float(v) for k, v in observed.items()
           if float(v) > 0 and k in kinds_on_board}
    if not obs:
        return p
    s_obs = sum(obs.values())
    target = {k: v / s_obs for k, v in obs.items()}
    for k in kinds_on_board:
        p.kappa.setdefault(k, 1.0)

    # 各组件产出对自己的 kappa 单调递增，所以迭代几次就收敛
    # （辐射协同/加热会让一次闭式不准，所以循环到误差 < 0.05pp）
    for _ in range(30):
        det = solve(board, p)
        total = sum(d.final for d in det.values()) or 1.0
        got: dict[str, float] = {}
        for d in det.values():
            got[d.kind] = got.get(d.kind, 0.0) + d.final / total
        worst = 0.0
        for kind, want in target.items():
            g = got.get(kind, 0.0)
            if g <= 0:
                continue
            ratio = want / g
            worst = max(worst, abs(math.log(max(1e-12, ratio))))
            p.kappa[kind] *= ratio ** 0.7
        if worst < 5e-4:            # ≈0.05pp
            break
    return p


def calibrate_epoch(board: Board, p: Params, target_share: float,
                    lo: float = 1.0, hi: float = 1e6) -> float:
    """反解「相位变化间隔」：让占候仪的产出占比等于观察值（二分）"""
    aug = [w for w in board.placed() if w.kind == "warp_augur"]
    if not aug or target_share <= 0:
        return p.epoch_seconds

    def share_at(sec: float) -> float:
        q = Params(**{**p.__dict__})
        q.epoch_seconds = sec
        det = solve(board, q)
        tot = sum(d.final for d in det.values()) or 1.0
        return sum(d.final for d in det.values() if d.kind == "warp_augur") / tot

    if share_at(hi) > target_share:      # 间隔再大也压不下来
        return hi
    for _ in range(60):
        mid = (lo + hi) / 2
        if share_at(mid) > target_share:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def fit_error(board: Board, observed: dict[str, float], p: Params) -> float:
    sh = shares(solve(board, p))
    rest = 1 - sum(observed.values())
    err = sum(abs(sh.get(k, 0.0) - v) for k, v in observed.items())
    got_rest = 1 - sum(sh.get(k, 0.0) for k in observed)
    return err + abs(got_rest - rest)
