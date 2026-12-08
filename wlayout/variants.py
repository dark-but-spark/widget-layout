#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可开关的变体（幻境 buff / 教义形态）

**注意**：这不是"每个组件一个互斥版本"。旧版 `game.js` 的 `specialUpgrades`
里没有任何互斥字段（`excludes/conflictsWith/mutuallyExclusive` 均 0 命中），
所以目前只有**全局/教义级**的两组互斥：
  1) 邻接形态：synergy（全算）vs flow（只算最强 3 个 + 拥挤惩罚）
  2) 幻境染色：plain vs brand（warp_tincture 解锁）
组件级若以后确认有互斥版本，把它们加进 `groups()` 的同一个组即可。

存档里能确认的几类「加成可开可关、且互相排斥」的东西：

| 组 | 变体 | 来源 | 效果 |
|---|---|---|---|
| `adjacency` | `synergy`（默认）/ `flow` | `doctrineLevels.flow` | Flow 只算最强 3 个邻居 + 拥挤惩罚（源码说明："Each widget counts only its three strongest neighbors and pays a crowding penalty for every extra adjacent tile"） |
| `skin` | `plain` / `brand` | `purchasedGlobals: warp_tincture` | 幻境染色（品牌变体），美术+效果变体 |
| `chamber` | 各标定模块 | `chamberTreat` / 校准槽 | 互相排斥（`exclusiveWith`），一次只能装一个 |

**同一组里只能选一个**，所以本模块把它们组织成组，供优化器枚举组合。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import save


@dataclass
class Variant:
    id: str
    cn: str
    group: str
    enabled: bool
    effect: str = ""
    params: dict = field(default_factory=dict)   # 选中时写进 model.Params


def groups(st: dict | None = None) -> dict[str, list[Variant]]:
    """从存档推导出当前可选项（按互斥组归类）"""
    st = st or save.load_state()
    up = st.get("upgrades") or {}
    level = up.get("doctrineLevels") or {}
    flow_lv = int((level.get("flow") or {}).get("level", 0))
    globals_ = set(up.get("purchasedGlobals") or [])
    out: dict[str, list[Variant]] = {}

    out["adjacency"] = [
        Variant("synergy", "协同（默认密度）", "adjacency", flow_lv == 0,
                "邻居全算，越挤越强", {"flow_level": 0}),
        Variant("flow", "Flow（只算最强 3 个）", "adjacency", flow_lv > 0,
                "只数最强 3 个邻居，多出来的相邻格子吃拥挤惩罚",
                {"flow_level": max(1, flow_lv)}),
    ]
    out["skin"] = [
        Variant("plain", "原色", "skin", "warp_tincture" not in globals_,
                "普通配色与效果", {}),
        Variant("brand", "幻境染色（brand）", "skin", "warp_tincture" in globals_,
                "warp_tincture 解锁的品牌变体", {}),
    ]
    return out


def current(st: dict | None = None) -> dict[str, str]:
    g = groups(st)
    return {name: next((v.id for v in vs if v.enabled), vs[0].id) for name, vs in g.items()}


def apply_choice(params, choices: dict[str, str], st: dict | None = None):
    """把选中的变体写进 Params"""
    g = groups(st)
    for name, vid in (choices or {}).items():
        for v in g.get(name, []):
            if v.id == vid:
                for k, val in v.params.items():
                    setattr(params, k, val)
    return params


def combinations(st: dict | None = None) -> list[dict[str, str]]:
    """所有互斥组合（每组取一个）"""
    g = groups(st)
    out = [{}]
    for name, vs in g.items():
        out = [dict(base, **{name: v.id}) for base in out for v in vs]
    return out


def describe(st: dict | None = None) -> list[dict]:
    st = st or save.load_state()
    rows = []
    for name, vs in groups(st).items():
        for v in vs:
            rows.append({"group": name, "id": v.id, "cn": v.cn,
                         "enabled": v.enabled, "effect": v.effect})
    return rows
