#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读存档 → Board"""
from __future__ import annotations

import base64
import io
import json
import os
from dataclasses import dataclass, field

from . import defs

SAVE_ROOT = os.path.join(os.environ.get("APPDATA", ""), "widget-idle-save-data", "game-saves-v1")
SAMPLE_SAVE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "data", "sample_save.json")


@dataclass
class Placed:
    iid: str
    kind: str
    level: int = 1
    mark: int = 1
    x: int = 0
    y: int = 0
    specials: set = field(default_factory=set)
    pocket: bool = False

    @property
    def w(self) -> int:
        return defs.size(self.kind)[0]

    @property
    def h(self) -> int:
        return defs.size(self.kind)[1]

    def cells(self, x: int | None = None, y: int | None = None) -> set[tuple[int, int]]:
        bx = self.x if x is None else x
        by = self.y if y is None else y
        return {(bx + i, by + j) for i in range(self.w) for j in range(self.h)}

    def clone(self) -> "Placed":
        return Placed(self.iid, self.kind, self.level, self.mark, self.x, self.y,
                      set(self.specials), self.pocket)


@dataclass
class Board:
    widgets: list[Placed]
    rows: int = 7
    cols: int = 4
    doctrine_levels: dict = field(default_factory=dict)
    palette: str = "mako"
    dark: bool = False

    def clone(self) -> "Board":
        return Board([w.clone() for w in self.widgets], self.rows, self.cols,
                     dict(self.doctrine_levels), self.palette, self.dark)

    def placed(self) -> list[Placed]:
        """真正摆在棋盘上的组件（Pocket 里的只是候选）"""
        return [w for w in self.widgets if not w.pocket]

    def by_iid(self) -> dict[str, Placed]:
        return {w.iid: w for w in self.widgets}

    def occupancy(self) -> dict[tuple[int, int], str]:
        occ = {}
        for w in self.placed():
            for c in w.cells():
                occ[c] = w.iid
        return occ

    def overlaps(self) -> list[tuple[str, str, tuple[int, int]]]:
        seen, bad = {}, []
        for w in self.placed():
            for c in w.cells():
                if c in seen:
                    bad.append((seen[c], w.iid, c))
                seen[c] = w.iid
        return bad

    def out_of_bounds(self) -> list[str]:
        return [w.iid for w in self.placed()
                if any(not (0 <= x < self.cols and 0 <= y < self.rows) for x, y in w.cells())]


def slot_path(key: str) -> str:
    b = base64.urlsafe_b64encode(key.encode()).decode().rstrip("=")
    return os.path.join(SAVE_ROOT, b + ".json")


def load_state(path: str | None = None) -> dict:
    """
    读存档根 state（公开接口）。

    找不到真实存档时回落到仓库自带示例 `data/sample_save.json`，
    这样没装游戏的人也能跑通所有命令（会在 stderr 打一行提示）。
    """
    if path:
        with io.open(path, encoding="utf-8") as fh:
            j = json.load(fh)
        return j.get("state", j)
    try:
        with io.open(slot_path("game-storage-new-active-slot"), encoding="utf-8") as fh:
            active = json.load(fh)["activeSlotId"]
        with io.open(slot_path("game-storage-new-" + active), encoding="utf-8") as fh:
            return json.load(fh).get("state", {})
    except Exception:
        sample = globals().get("SAMPLE_SAVE")
        if sample and os.path.exists(sample):
            import sys as _sys
            print(f"[提示] 未找到本机存档，改用示例存档 {os.path.basename(sample)}"
                  f"（可用 --save 指定）", file=_sys.stderr)
            with io.open(sample, encoding="utf-8") as fh:
                return json.load(fh).get("state", {})
        raise FileNotFoundError(
            "读不到存档：请确认游戏存档存在，或用 --save 指定 JSON（也可用 data/sample_save.json）")


def load_board(path: str | None = None, include_pocket: bool = True,
               apply_blueprints: bool = True) -> Board:
    st = load_state(path)
    src = list(st.get("placedWidgets") or [])
    have = {w.get("instanceId") for w in src}
    if include_pocket:
        for w in st.get("riftWidgets") or []:
            if w.get("instanceId") not in have:
                w = dict(w)
                w["position"] = {"x": 0, "y": 0}
                w["_pocket"] = True
                src.append(w)
    ws = []
    for w in src:
        p = w.get("position") or {}
        ws.append(Placed(
            iid=w.get("instanceId") or f"{w.get('widgetId')}-{len(ws)}",
            kind=w.get("widgetId") or "?",
            level=int(w.get("level") or 1),
            mark=int(w.get("mark") or 1),
            x=int(p.get("x", 0)),
            y=int(p.get("y", 0)),
            specials=set(w.get("specialUpgrades") or []),
            pocket=bool(w.get("_pocket")),
        ))
    up = st.get("upgrades") or {}
    doctrine = up.get("doctrineLevels") or {}
    rows = int(up.get("gridRows") or 7)
    if apply_blueprints:
        # 转生解锁的组件升级（blueprint）是永久生效的，直接并进 specials
        try:
            from . import ascension as _asc
            bp = _asc.blueprints(st)
            for w in ws:
                extra = bp.get(w.kind) or []
                if extra:
                    w.specials |= set(extra)
        except Exception:
            pass
    settings = st.get("settings") or {}
    return Board(ws, rows=rows, cols=4, doctrine_levels=doctrine,
                 palette=str(settings.get("colorPalette") or "mako"),
                 dark=bool(settings.get("darkMode")))
