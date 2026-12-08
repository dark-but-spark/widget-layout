#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读 tools/watch.py 的采样日志，得到「真实操作频率」并喂给模型"""
from __future__ import annotations

import csv
import io
import json
import os

DEFAULT_LOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "out", "watch.csv")
DEFAULT_LATEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "out", "watch_latest.json")


def load_rows(path: str = DEFAULT_LOG) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows = []
    with io.open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append(r)
    return rows


def rates(path: str = DEFAULT_LOG, window: int = 15) -> dict[str, float]:
    """最近 window 次采样的中位数频率（次/小时），键 = '组件.计数器'"""
    rows = load_rows(path)[-window:]
    if not rows:
        return {}
    keys = [k for k in rows[0] if k.startswith("rate:")]
    out = {}
    for k in keys:
        vals = []
        for r in rows:
            try:
                vals.append(float(r.get(k) or 0))
            except ValueError:
                pass
        if vals:
            vals.sort()
            out[k[len("rate:"):]] = vals[len(vals) // 2]
    return out


def aggregate(rate: dict[str, float], widget: str) -> float:
    """某组件所有计数器的频率之和（用于喂 Inputs）"""
    return sum(v for k, v in rate.items() if k.startswith(widget + "."))


def to_inputs(rate: dict[str, float], base=None):
    """把采样频率映射成 interaction.Inputs"""
    from .interaction import Inputs
    inp = base or Inputs()
    if rate:
        c = aggregate(rate, "nut_cutter")            # platesCut + feedHits + heat
        if c > 0:
            inp.clicks_per_hour = c
        k = aggregate(rate, "char_crusher")
        if k > 0:
            inp.keys_per_hour = k
        j = aggregate(rate, "dino")
        if j > 0:
            inp.jumps_per_hour = j
        s = aggregate(rate, "warp_machine")
        if s > 0:
            inp.spins_per_hour = s
        caught = rate.get("warp.obolsCaught", 0.0)
        gained = rate.get("warp.obolsGained", 0.0)
        if gained > 0:
            inp.obol_catch_ratio = min(1.0, caught / gained)
    return inp


def latest(path: str = DEFAULT_LATEST) -> dict:
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)
