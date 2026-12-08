#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""转生永久加成（ascension salvage）

存档：`ascension.recoveries[]`（解锁了哪些）+ `ascension.salvageLevels{}`（等级）

源码里每级的效果来自 tuning 表 `m5`（game.js）：

```js
m5 = { skilledHandsMultPerRank: 1.1, warpEchoPerRank: .1, luckRollsPerRank: .1,
       headStartLevelsPerRank: 5, shopDiscountPctPerRank: 1,
       couponBookCap: [12,16,20,24], couponPremiumChance: [.2,.25,.3,.35,.4],
       offlineAccretionRate: [.1,.12,.15,.18,.21,.25], obolCarryCap: [0,25,50,100,200],
       covenantSlots: [0,1,2], unseenWeight: [1,2,3,4,5], couponExtraCards: [0,2],
       tripObolShare: [0,1], kitLevel: 1 }
```

**直接影响产出的只有三条**：

| salvage | 每级效果 | 接进模型的方式 |
|---|---|---|
| `skilled_hands` | `×1.1` 全局产出 | `Params.ascension_mult` |
| `warp_echo` | `+0.1` Warp Echo 倍率 | `Params.warp_echo_mult` |
| `trip_obols` | `tripObolShare`（1 = 出行带回 obol） | 番茄钟出行收益 |

其余（luck / regular / premium / unseen / mint_extra / pages / obols / covenant / pocket /
copier_ink / cmyk / warp_bad_batch / communion）是券、槽位、蓝图类，不直接乘产出。
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field

SKILLED_HANDS_PER_RANK = 1.1
WARP_ECHO_PER_RANK = 0.1
TRIP_OBOL_SHARE = [0, 1]

# 不直接影响产出、但值得展示的项
NON_PRODUCTION = {
    "luck": "券的稀有度重掷次数（每级 +0.1 次）",
    "regular": "商店折扣（每级 1%）",
    "premium": "券的高级概率档",
    "unseen": "未收集权重档",
    "mint_extra": "铸券额外卡",
    "pages": "券册容量档",
    "obols": "可携带 obol 上限档 [0,25,50,100,200]",
    "covenant": "盟约槽位 [0,1,2]",
    "pocket": "Warp Pocket 槽位",
    "copier_ink": "复印机墨水蓝图",
    "cmyk": "CMYK 蓝图",
    "warp_bad_batch": "坏批次蓝图",
    "communion": "幻境共融",
}


DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "data", "ascension.json")
_NODES: dict = {}


def nodes() -> dict:
    """data/ascension.json（从 game.js 的 jC 提取：59 个节点，12 个解锁组件升级）"""
    global _NODES
    if not _NODES:
        import json
        if os.path.exists(DATA):
            with io.open(DATA, encoding="utf-8") as fh:
                _NODES.update(json.load(fh))
    return _NODES


def blueprints(st: dict) -> dict[str, list[str]]:
    """
    转生解锁的「组件升级」：{组件 kind: [special id, ...]}

    这些不是乘数，而是**改变产出手段**（例：copier_ink → 复印机无限墨、
    entropy_pressure → 熵灯过压、water_symbiosis → 水族箱共生）。
    """
    a = derive(st)
    out: dict[str, list[str]] = {}
    for nid, n in nodes().items():
        if not n.get("widgetId") or not n.get("sourceId"):
            continue
        if a.level(nid) <= 0:
            continue
        out.setdefault(n["widgetId"], []).append(n["sourceId"])
    return out


@dataclass
class Ascension:
    levels: dict = field(default_factory=dict)     # salvage id → 等级
    production_mult: float = 1.0                   # skilled_hands
    warp_echo_mult: float = 1.0                    # warp_echo
    trip_obol_share: int = 0                       # trip_obols
    notes: list = field(default_factory=list)

    def level(self, key: str) -> int:
        return int(self.levels.get(key, 0) or 0)


def derive(st: dict) -> Ascension:
    asc = st.get("ascension") or {}
    levels: dict = {}
    for r in asc.get("recoveries") or []:          # 解锁即 1 级
        levels[r] = max(1, int(levels.get(r, 0)))
    for k, v in (asc.get("salvageLevels") or {}).items():
        try:
            levels[k] = max(levels.get(k, 0), int(v))
        except (TypeError, ValueError):
            pass
    a = Ascension(levels=levels)
    a.production_mult = SKILLED_HANDS_PER_RANK ** a.level("skilled_hands")
    a.warp_echo_mult = 1.0 + WARP_ECHO_PER_RANK * a.level("warp_echo")
    lv = a.level("trip_obols")
    a.trip_obol_share = TRIP_OBOL_SHARE[min(lv, len(TRIP_OBOL_SHARE) - 1)] if lv else 0
    for k, lvl in sorted(levels.items()):
        if k in NON_PRODUCTION:
            a.notes.append(f"{k} Lv{lvl}：{NON_PRODUCTION[k]}")
    return a


def describe(st: dict) -> list[dict]:
    a = derive(st)
    rows = [
        {"key": "skilled_hands", "level": a.level("skilled_hands"),
         "effect": f"全局产出 ×{a.production_mult:.3f}（每级 ×1.1）", "wired": True},
        {"key": "warp_echo", "level": a.level("warp_echo"),
         "effect": f"Warp Echo ×{a.warp_echo_mult:.2f}（每级 +0.1）", "wired": True},
        {"key": "trip_obols", "level": a.level("trip_obols"),
         "effect": f"番茄钟出行带回 obol = {a.trip_obol_share}", "wired": True},
    ]
    for k, lvl in sorted(a.levels.items()):
        if k in NON_PRODUCTION:
            rows.append({"key": k, "level": lvl, "effect": NON_PRODUCTION[k], "wired": False})
    return rows
