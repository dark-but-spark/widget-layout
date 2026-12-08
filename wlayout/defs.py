#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""组件定义（从旧版 game.js 提取，见 tools/extract_defs.py）"""
from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass, field

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


@dataclass(frozen=True)
class Special:
    id: str
    name: str = ""
    effect: float = 1.0
    required_level: int = 1
    required_mark: int = 0


@dataclass(frozen=True)
class Definition:
    id: str
    name: str
    width: int
    height: int
    base_production: float
    specials: list[Special] = field(default_factory=list)

    def special(self, sid: str) -> Special | None:
        for s in self.specials:
            if s.id == sid:
                return s
        return None


_CACHE: dict[str, Definition] = {}
_PALETTES: dict = {}


def palettes() -> dict:
    """data/palettes.json（游戏里的 12 套配色）"""
    if not _PALETTES:
        path = os.path.join(DATA, "palettes.json")
        if os.path.exists(path):
            with io.open(path, encoding="utf-8") as fh:
                _PALETTES.update(json.load(fh))
    return _PALETTES


def palette_colors(name: str = "mako", dark: bool = False) -> list[str]:
    p = palettes().get(name) or palettes().get("mako") or {}
    cols = p.get("colors_dark" if dark else "colors") or []
    return cols or ["#415564", "#37627B", "#307088", "#2E7E89", "#3E8A89", "#59948B", "#789B92"]


def load(path: str | None = None) -> dict[str, Definition]:
    """读取 data/widgets.json（首次调用后缓存）"""
    global _CACHE
    if _CACHE:
        return _CACHE
    p = path or os.path.join(DATA, "widgets.json")
    with io.open(p, encoding="utf-8") as fh:
        raw = json.load(fh)
    for wid, w in raw.items():
        _CACHE[wid] = Definition(
            id=wid,
            name=w.get("name") or wid,
            width=int(w.get("width") or 1),
            height=int(w.get("height") or 1),
            base_production=float(w.get("baseProduction") or 0.0),
            specials=[Special(id=s["id"], name=s.get("name") or "",
                              effect=float(s.get("effectValue") or 1.0),
                              required_level=int(s.get("requiredLevel") or 1),
                              required_mark=int(s.get("requiredMark") or 0))
                      for s in (w.get("specialUpgrades") or [])],
        )
    return _CACHE


def size(kind: str) -> tuple[int, int]:
    d = load().get(kind)
    return (d.width, d.height) if d else (1, 1)


def base(kind: str) -> float:
    """基础产出；为 0 的交互型组件用游戏内的 kC 兜底值"""
    d = load().get(kind)
    b = d.base_production if d else 0.0
    if b > 0:
        return b
    return KC_FALLBACK.get(kind, 0.0)


# game.js: kC={nut_cutter:1, thermal_slider:75, char_crusher:10}
KC_FALLBACK = {
    "nut_cutter": 1.0, "thermal_slider": 75.0, "char_crusher": 10.0,
    # warp_* 的产出走幻境符系统（占候仪=相位爆发 cDs；织机=老虎机赔付；灵膏=双向兑换），
    # 没有 baseProduction，所以这里不给标称值，由 model 里的专用公式处理。
}

# 交互型（radiant）参数：game.js bws + n0e + Tws
RADIANT = {
    "nut_cutter":     {"max_fraction": 0.75,  "half_level": 100, "mark_mult": 1.1},
    "thermal_slider": {"max_fraction": 0.12,  "half_level": 60,  "mark_mult": 1.1},
    "char_crusher":   {"max_fraction": 0.275, "half_level": 40,  "mark_mult": 1.1},
}
RADIANT_VS = 0.2        # game.js Tws = 1/5
RADIANT_SPECIAL = {     # 必须拥有该升级才会辐射
    "nut_cutter": "nut_cutter_synergy",
    "thermal_slider": "thermal_slider_synergy",
    "char_crusher": "char_crusher_synergy",
}

CHANNEL = {
    "nut_cutter": "click", "thermal_slider": "click", "clock": "click",
    "dino": "click", "load": "click", "loading_bar": "click",
    "char_crusher": "typing",
    "warp_machine": "obol", "warp_augur": "obol", "warp_salve": "obol",
}

SHORT = {
    "nut_cutter": "CUT", "clock": "CLK", "char_crusher": "CRU", "jukebox": "JUK",
    "thermal_slider": "SLD", "water": "AQA", "clipboard": "CPY", "load": "LOD",
    "dino": "DNO", "screen_time": "LMP", "weather": "WTH", "loading_bar": "BAR",
    "pomodoro": "POM", "warp_machine": "MCH", "warp_augur": "AUG", "warp_salve": "SLV",
}

CN_NAME = {
    "nut_cutter": "冲压", "water": "水族箱", "char_crusher": "粉碎机", "clipboard": "复印",
    "clock": "时钟", "thermal_slider": "滑杆", "screen_time": "熵灯", "weather": "天气",
    "loading_bar": "进度条", "load": "负载", "dino": "恐龙", "jukebox": "音乐盒",
    "pomodoro": "番茄钟", "warp_machine": "织机", "warp_augur": "占侯仪", "warp_salve": "灵膏",
}
