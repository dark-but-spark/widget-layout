#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""存档里的「能力开关」→ 模型参数

这些开关会直接改计算，之前没接：

| 开关 | 存档位置 | 影响 |
|---|---|---|
| Attunement（教义等级） | `upgrades.doctrineLevels.attunement` | `covenantScale = min(50, 1+0.02×L)`，同时乘占候仪爆发和复印产出（game.js `mOt()`） |
| 宝石 Jewel | `upgrades.jewelAttachedTo` / `widgetJewelPlus4` | 挂载组件 `final = final×1.04+21`（`H0e/V0e`） |
| 全局输入 | `settings.globalInputEnabled` | 关掉后点击/打字只在窗口内算（后台可触发失效） |
| 自动光标 | `upgrades.autoCursorOwned` + `autoCursorGrantedPlaytimeMs` | 自动点击，不需要人操作也出板材 |
| 幻境系全局 | `upgrades.purchasedGlobals` | `warp_coins / warp_rift / warp_communion / warp_slingshot / warp_dead_letter_office / warp_eldritch_frequencies / warp_bad_batch …` 分别打开对应机制 |
| 转生永久加成 | `ascension.salvageLevels` | 各 recovery 的等级（covenant/obols/luck/…） |
| 搅拌器 | `upgrades.ownedAgitators` | `conveyor / attractor`，影响合成与吸引 |
"""
from __future__ import annotations

from dataclasses import dataclass, field

COVENANT_PER_LEVEL = 0.02      # mOt: 1 + 0.02×L
COVENANT_CAP = 50.0            # vws
JEWEL_MULT = 1.04              # H0e
JEWEL_FLAT = 21.0              # V0e

# 幻境系全局解锁 → 影响的机制
WARP_GLOBALS = {
    "warp_coins": "幻境符系统（生成/拾取）",
    "warp_rift": "裂隙拾取",
    "warp_communion": "祝福（Bless）",
    "warp_slingshot": "滑杆巡航（持续产出）",
    "warp_dead_letter_office": "复印机传真",
    "warp_eldritch_frequencies": "音乐盒 eldritch 曲目",
    "warp_bad_batch": "冲压坏批次（会掉产出）",
    "warp_tincture": "幻境染色（品牌变体）",
    "warp_strands_of_time": "时间链",
    "warp_mojibake": "粉碎机乱码",
    "warp_twenty_thousand_leagues": "深潜",
    "antigravity_machine": "反重力机器",
    "orrery_module": "星盘模块",
}


@dataclass
class Flags:
    covenant_scale: float = 1.0
    attunement_level: int = 0
    jewel_iid: str | None = None
    jewel_enabled: bool = False
    global_input: bool = True
    auto_cursor: bool = False
    auto_cursor_hours: float = 0.0
    globals: set = field(default_factory=set)
    salvage: dict = field(default_factory=dict)
    agitators: set = field(default_factory=set)
    raw: dict = field(default_factory=dict)

    def warp_enabled(self) -> bool:
        return "warp_coins" in self.globals

    def has(self, flag: str) -> bool:
        return flag in self.globals


def derive(st: dict) -> Flags:
    up = st.get("upgrades") or {}
    asc = st.get("ascension") or {}
    settings = st.get("settings") or {}
    level = int(((up.get("doctrineLevels") or {}).get("attunement") or {}).get("level", 0))
    cov = min(COVENANT_CAP, 1.0 + COVENANT_PER_LEVEL * level) if level > 0 else 1.0
    return Flags(
        covenant_scale=cov,
        attunement_level=level,
        jewel_iid=up.get("jewelAttachedTo"),
        jewel_enabled=bool(up.get("jewelAttachedTo")),
        global_input=bool(settings.get("globalInputEnabled", True)),
        auto_cursor=bool(up.get("autoCursorOwned")),
        auto_cursor_hours=float(up.get("autoCursorGrantedPlaytimeMs") or 0) / 3.6e6,
        globals=set(up.get("purchasedGlobals") or []),
        salvage=dict(asc.get("salvageLevels") or {}),
        agitators=set(up.get("ownedAgitators") or []),
        raw=up,
    )


def describe(f: Flags) -> list[dict]:
    """列出所有开关（给 CLI 打印），标注是否已接进模型"""
    rows = [
        {"flag": "attunement_level", "value": f.attunement_level,
         "effect": f"covenantScale = {f.covenant_scale:.2f}（爆发与复印都乘它）", "wired": True},
        {"flag": "jewel", "value": f.jewel_iid,
         "effect": f"挂载组件 ×{JEWEL_MULT}+{JEWEL_FLAT:.0f}", "wired": True},
        {"flag": "global_input", "value": f.global_input,
         "effect": "关掉后点击/打字只算窗口内（后台触发失效）", "wired": True},
        {"flag": "auto_cursor", "value": f.auto_cursor,
         "effect": f"自动点击（已累计 {f.auto_cursor_hours:.0f}h）", "wired": True},
        {"flag": "agitators", "value": sorted(f.agitators),
         "effect": "搅拌器：conveyor/attractor", "wired": False},
    ]
    for g, desc in WARP_GLOBALS.items():
        if g in f.globals:
            rows.append({"flag": g, "value": "on", "effect": desc, "wired": True})
    for k, v in f.salvage.items():
        rows.append({"flag": f"salvage:{k}", "value": v,
                     "effect": "转生永久加成", "wired": False})
    return rows
