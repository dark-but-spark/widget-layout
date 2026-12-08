#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""升级 ROI：布局能涨多少 vs 升级能涨多少

结论先说：**布局是二阶杠杆**。在组件等级/刻印/升级固定的前提下，重新摆放只能改变
邻接协同那一项（每个邻居 +0.1~+0.45 的倍率），实测天花板约 +10%~+26%；
而一个 **Mark +1 就是该组件 ×100**（`qO(mark)=100^(mark-1)`），等级 +1 约 ×(1+1/level)。
所以「大产出变化」几乎都来自升级，本模块把两条路放在同一张表里比。

成本公式（game.js 反查）：
  等级   Jvt(def, target) = def.baseCost × (levelCostScale ?? 1) × costMultiplier^target
                            （baseCost=0 的交互组件用 5 × costMultiplier^target）
  特殊   hws(cost, mark)  = ceil(cost × 100^(mark-1) × 0.25)
  教义   pZe(id, level)   = floor(baseCost × costMultiplier^level)
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import defs, model
from .save import Board, Placed

GLOBAL_COST_MULT = 1.15      # game.js: KQ.widget.costMultiplier
SPECIAL_MARK_SCALE = 0.25    # game.js: gws
DOCTRINE = {
    "workshop":   {"baseCost": 1000.0,   "costMultiplier": 1.15},
    "synergy":    {"baseCost": 6e6,      "costMultiplier": 1.15},
    "attunement": {"baseCost": 25e9,     "costMultiplier": 1.15},
    "flow":       {"baseCost": 1000.0,   "costMultiplier": 1.15},
}


def level_cost(defn, target_level: int) -> float:
    """把某组件升到 target_level 的单价（game.js Jvt）"""
    base = float(getattr(defn, "base_production", 0) or 0)
    raw = _raw(defn)
    scale = raw.get("levelCostScale") or 1.0
    base_cost = raw.get("baseCost") or 0.0
    mult = raw.get("costMultiplier") or GLOBAL_COST_MULT
    t = max(1, int(target_level))
    if base_cost == 0:
        return 5.0 * (mult ** t)
    return base_cost * scale * (mult ** t)


def special_cost(defn, special_id: str, mark: int) -> float:
    """特殊升级的价格（随 Mark 缩放）"""
    s = defn.special(special_id)
    if not s:
        return 0.0
    raw = _raw_special(defn, special_id)
    base = float(raw.get("cost") or 0.0)
    return math.ceil(base * model.mark_mult(mark) * SPECIAL_MARK_SCALE)


def doctrine_cost(name: str, level: int) -> float:
    cfg = DOCTRINE.get(name) or {"baseCost": 1000.0, "costMultiplier": 1.15}
    return math.floor(cfg["baseCost"] * (cfg["costMultiplier"] ** max(0, level)))


def _raw(defn):
    import io
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "widgets.json")
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh).get(defn.id, {})


def _raw_special(defn, sid: str):
    for s in (_raw(defn).get("specialUpgrades") or []):
        if s.get("id") == sid:
            return s
    return {}


@dataclass
class Option:
    kind: str          # widget kind 或 "doctrine:workshop"
    action: str        # "level+1" / "mark+1" / "special:<id>" / "doctrine+1"
    cost: float
    delta: float       # 绝对产出增量（模型口径）
    note: str = ""

    @property
    def delta_pct(self) -> float:
        return self.delta  # 由调用方填成百分比


def _total(board: Board, p: model.Params) -> float:
    return sum(model.channels(model.solve(board, p)).values())


def options(board: Board, p: model.Params | None = None) -> list[Option]:
    """列出所有可执行的升级，并算出模型口径的产出增量"""
    p = p or model.Params()
    base = _total(board, p)
    out: list[Option] = []

    for w in board.placed():
        d = defs.load().get(w.kind)
        if not d:
            continue

        # 等级 +1
        b2 = board.clone()
        for x in b2.widgets:
            if x.iid == w.iid:
                x.level += 1
        t2 = _total(b2, p)
        out.append(Option(w.kind, "level+1", level_cost(d, w.level + 1), t2 - base,
                          f"Lv{w.level}→{w.level + 1}"))

        # Mark +1（不给价格：Mark 不是用 widgets 买的，但量级最大）
        b3 = board.clone()
        for x in b3.widgets:
            if x.iid == w.iid:
                x.mark += 1
        t3 = _total(b3, p)
        out.append(Option(w.kind, "mark+1", float("nan"), t3 - base,
                          f"Mk{w.mark}→{w.mark + 1}（×{model.mark_mult(w.mark + 1) / model.mark_mult(w.mark):.0f}）"))

        # 未拥有的特殊升级
        for s in d.specials:
            if s.id in w.specials or s.effect <= 1:
                continue
            if w.level < s.required_level or (s.required_mark and w.mark < s.required_mark):
                continue
            b4 = board.clone()
            for x in b4.widgets:
                if x.iid == w.iid:
                    x.specials.add(s.id)
            t4 = _total(b4, p)
            if t4 - base > 0:
                out.append(Option(w.kind, f"special:{s.id}",
                                  special_cost(d, s.id, w.mark), t4 - base,
                                  f"{s.effect:g}× ({s.name})"))

    # 教义
    for name in ("workshop", "synergy", "attunement", "flow"):
        lv = int((board.doctrine_levels.get(name) or {}).get("level", 0))
        b5 = board.clone()
        b5.doctrine_levels[name] = {"level": lv + 1}
        t5 = _total(b5, p)
        if t5 - base > 0:
            out.append(Option(f"doctrine:{name}", "doctrine+1",
                              doctrine_cost(name, lv + 1), t5 - base, f"{name} Lv{lv}→{lv + 1}"))

    out.sort(key=lambda o: (-(o.delta / o.cost) if o.cost and o.cost == o.cost and o.cost > 0
                            else -math.inf))
    return out


def headroom(board: Board, p: model.Params | None = None) -> dict:
    """
    布局的理论天花板：假设每台组件都与「耦合最强」的邻居贴满 8 邻域，
    加热也拉满，看产出最多能到现在的几倍 —— 用来判断"再调布局还有多少空间"。

    辐射项（冲压/粉碎机/滑杆）已包含在 final 里，这里按当前值 ×1.5 的余量估。
    """
    p = p or model.Params()
    det = model.solve(board, p)
    cur = sum(d.final for d in det.values()) or 1.0
    kinds = {d.kind for d in det.values()}

    def max_coupling(kind: str) -> float:
        vals = [model.COUPLING.get((kind, k), 0.0) for k in kinds]
        vals += [model.COUPLING.get((k, kind), 0.0) for k in kinds]
        return max(vals + [0.0])

    upper = 0.0
    for d in det.values():
        mc = max_coupling(d.kind)
        radiant = max(0.0, d.final - d.static * d.link * d.heat)
        upper += d.static * (1.0 + 8.0 * mc) * max(1.0, d.heat) + radiant * 1.5
    # 占候仪爆发与布局无关，原样保留
    upper += sum(max(0.0, d.heat) for d in det.values() if d.kind == "warp_augur")
    return {"current": cur, "upper_bound": max(upper, cur), "ratio": max(upper, cur) / cur}


def blueprint_roi(board, params: model.Params | None = None) -> list[dict]:
    """
    还没解锁的「转生蓝图」（转生节点解锁某组件升级）值多少。

    两类：
      · 乘数型（effectValue>1）→ 直接改静态产出，可算 Δ
      · 机制型（effectValue=1，改变"怎么产出"）→ 静态不变；
        若 `interaction.UNLOCK_EFFECTS` 里有它，就按交互口径估 Δ；
        否则标 `mechanic=True`（需要实测/新机制建模）
    """
    from . import ascension as asc_mod
    from . import defs as _defs
    from . import history as _hist
    from . import interaction as _it
    from . import save

    p = params or model.Params()
    prior = sum(model.channels(model.solve(board, p)).values())
    st = save.load_state()
    lv = asc_mod.derive(st)
    nodes_all = {k: v for k, v in asc_mod.nodes().items() if v.get("widgetId") and v.get("sourceId")}
    kinds = {w.kind: w for w in board.placed()}

    rows = []
    for nid, n in nodes_all.items():
        if lv.level(nid) > 0:
            continue
        kind, spec = n["widgetId"], n["sourceId"]
        w = kinds.get(kind)
        if w is None:
            continue
        d = _defs.load().get(kind)
        sp = d.special(spec) if d else None
        effect = sp.effect if sp else 1.0

        b2 = board.clone()
        for x in b2.widgets:
            if x.kind == kind:
                x.specials.add(spec)
        delta = sum(model.channels(model.solve(b2, p)).values()) - prior
        row = {"salvage": nid, "widget": kind, "special": spec,
               "effect": effect, "delta": delta,
               "delta_pct": (delta / prior * 100) if prior else 0.0,
               "mechanic": effect <= 1.0}

        # 机制型：若交互层认识这个升级，按交互口径估收益
        if row["mechanic"] and spec in _it.UNLOCK_EFFECTS:
            try:
                h = _hist.load()
                inp = _it.Inputs()
                units = _it.measured_units(h, lifetime=False)
                before = _it.table(board, p, inp, units, h)
                after = _it.table(b2, p, inp, units, h)
                vb = next((r["value_per_hour"] for r in before if r["kind"] == kind), 0.0)
                va = next((r["value_per_hour"] for r in after if r["kind"] == kind), 0.0)
                if vb > 0:
                    row["delta"] = va - vb
                    row["delta_pct"] = (va / vb - 1) * 100
                    row["mechanic"] = False
                    row["note"] = _it.UNLOCK_EFFECTS[spec]["desc"]
            except Exception:
                pass
        row.setdefault("note", (sp.name if sp else spec))
        rows.append(row)
    rows.sort(key=lambda r: -r["delta"])
    return rows
