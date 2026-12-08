#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""【已废弃】第一版单文件原型（1×1 简化模型 + BBO）。

被 wlayout/ 包取代：现在用游戏真实尺寸与源码公式，见 README。
保留仅作历史对照。
"""
widget-layout —— Widget Idle 棋盘布局优化小工具

思路照 WireMask-BBO（论文思路，不是论文项目）：
  1) 连接面积排序   → 谁先放
  2) wire-mask 贪心解码 → 每块在所有空格里挑"边际收益最高"的格
  3) BBO 外层（RS / 交换 / 信任域插入）→ 在"顺序"空间搜索

用法:
  python wlayout.py                                  # 当前存档 + balanced
  python wlayout.py --objective all --topk 10
  python wlayout.py --objective click --budget 3000
  python wlayout.py --wps 1.56e41                    # 校准（只影响 obol 口径）
  python wlayout.py --json out.json

依赖: Python 3.9+，仅标准库。存档自动读 %APPDATA%\\widget-idle-save-data
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import random

# ============================== 配置 ==============================
BASE = {
    "nut_cutter": 1.00, "char_crusher": 0.80, "thermal_slider": 0.85, "clock": 0.35,
    "jukebox": 0.25, "load": 0.30, "weather": 0.22, "loading_bar": 0.28,
    "water": 0.20, "screen_time": 0.40, "clipboard": 0.45, "dino": 0.18,
    "pomodoro": 0.32, "warp_machine": 0.26, "warp_augur": 0.10, "warp_salve": 0.30,
}
MARK_MULT = 2.2
LEVEL_POW = 1.0
NEIGHBOR_BONUS = 0.18
PAIR_BONUS = {
    ("thermal_slider", "water"): 0.55, ("thermal_slider", "screen_time"): 0.25,
    ("water", "screen_time"): 0.30, ("water", "clipboard"): 0.45,
    ("load", "clipboard"): 0.35, ("nut_cutter", "char_crusher"): 0.20,
    ("clock", "thermal_slider"): 0.15, ("clock", "load"): 0.15,
    ("loading_bar", "dino"): 0.10, ("jukebox", "dino"): 0.10,
    ("weather", "dino"): 0.10, ("weather", "water"): 0.10,
}
DRIVER = {
    "nut_cutter": "click", "thermal_slider": "click", "clock": "click",
    "dino": "click", "load": "click", "loading_bar": "click",
    "char_crusher": "typing",
    "warp_machine": "obol", "warp_augur": "obol", "warp_salve": "obol",
}
CLICK_PER_HOUR = 1200
TYPING_PER_HOUR = 3000
SALVE_RATE = 0.004
HYPEREDGES = {
    "heat":   {"thermal_slider", "water", "screen_time", "clock"},
    "copier": {"water", "clipboard", "load"},
    "arcade": {"dino", "loading_bar", "jukebox", "weather"},
    "core":   {"nut_cutter", "char_crusher", "thermal_slider", "clock"},
    "warp":   {"warp_machine", "warp_augur", "warp_salve", "pomodoro"},
}
PRESETS = {
    "idle":     {"idle": 1.0, "click": 0.05, "typing": 0.05, "obol": 0.05},
    "click":    {"idle": 0.05, "click": 1.0, "typing": 0.10, "obol": 0.05},
    "typing":   {"idle": 0.05, "click": 0.10, "typing": 1.0, "obol": 0.05},
    "obol":     {"idle": 0.05, "click": 0.05, "typing": 0.05, "obol": 1.0},
    "balanced": {"idle": 1.0, "click": 0.6, "typing": 0.5, "obol": 0.8},
}
SHORT = {"nut_cutter": "CUT", "clock": "CLK", "char_crusher": "CRU", "jukebox": "JUK",
         "thermal_slider": "SLD", "water": "AQA", "clipboard": "CPY", "load": "LOD",
         "dino": "DNO", "screen_time": "LMP", "weather": "WTH", "loading_bar": "BAR",
         "pomodoro": "POM", "warp_machine": "MCH", "warp_augur": "AUG", "warp_salve": "SLV"}
CH = ("idle", "click", "typing", "obol")
SCALE = {"idle": 1.0,
         "click": CLICK_PER_HOUR / 3600.0 * 0.05,
         "typing": TYPING_PER_HOUR / 3600.0 * 0.02,
         "obol": SALVE_RATE / 1e38}
SAVE_ROOT = os.path.join(os.environ.get("APPDATA", ""), "widget-idle-save-data", "game-saves-v1")
ROWS, COLS = 7, 4
CELLS = [(x, y) for y in range(ROWS) for x in range(COLS)]
NB4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


# ============================== 读存档 ==============================
def slot_path(key: str) -> str:
    b = base64.urlsafe_b64encode(key.encode()).decode().rstrip("=")
    return os.path.join(SAVE_ROOT, b + ".json")


def load_widgets(path: str | None = None, include_pocket: bool = True):
    if path:
        st = json.load(io.open(path, encoding="utf-8"))
        st = st.get("state", st)
    else:
        active = json.load(io.open(slot_path("game-storage-new-active-slot"),
                                   encoding="utf-8"))["activeSlotId"]
        st = json.load(io.open(slot_path("game-storage-new-" + active),
                               encoding="utf-8")).get("state", {})
    src = list(st.get("placedWidgets") or [])
    have = {w.get("instanceId") for w in src}
    if include_pocket:
        for w in st.get("riftWidgets") or []:
            if w.get("instanceId") not in have:
                w = dict(w)
                w["position"] = {"x": 0, "y": 0}
                w["_pocket"] = True
                src.append(w)
    out = []
    for w in src:
        p = w.get("position") or {}
        out.append(dict(id=w.get("instanceId"), widget=w.get("widgetId"),
                        level=w.get("level") or 1, mark=w.get("mark") or 1,
                        x=p.get("x", 0), y=p.get("y", 0),
                        pocket=bool(w.get("_pocket"))))
    return out


# ============================== 模型 ==============================
def base_output(w) -> float:
    return (BASE.get(w["widget"], 0.1) * (w["level"] / 100.0) ** LEVEL_POW
            * MARK_MULT ** max(0, (w["mark"] or 1) - 1))


def channels(ws):
    occ = {(w["x"], w["y"]): w for w in ws}
    ch = {k: 0.0 for k in CH}
    for w in ws:
        nb, pair = 0, 0.0
        for dx, dy in NB4:
            o = occ.get((w["x"] + dx, w["y"] + dy))
            if o is None:
                continue
            nb += 1
            pair += PAIR_BONUS.get(tuple(sorted((w["widget"], o["widget"]))), 0.0)
        ch[DRIVER.get(w["widget"], "idle")] += base_output(w) * (1.0 + NEIGHBOR_BONUS * nb + pair)
    return ch


def coefs(weights, norm, pps):
    return [weights.get(k, 0.0) * SCALE[k] * (pps if k == "obol" else 1.0) / (norm.get(k) or 1e-9)
            for k in CH]


def weighted(ch, weights, norm, pps):
    c = coefs(weights, norm, pps)
    return sum(c[i] * ch[CH[i]] for i in range(4))


def score(ws, weights, norm, pps):
    ch = channels(ws)
    return weighted(ch, weights, norm, pps), ch


# ============================== 1) 连接面积 ==============================
def conn_area(widget: str) -> float:
    return sum(len(h) for h in HYPEREDGES.values() if widget in h)


def order_by_area(ws):
    return sorted(ws, key=lambda w: -conn_area(w["widget"]))


# ============================== 2) wire-mask 贪心解码 ==============================
def decode(order, weights, norm, pps, wmask=None):
    """逐块放置；每块在所有空格（= wire mask 有效位）里取边际收益最高者"""
    coef = coefs(weights, norm, pps)
    occ = {}                                  # (x,y) -> (base, ch_idx, widget)
    acc = [0.0, 0.0, 0.0, 0.0]
    placed, free = [], set(CELLS)
    val = 0.0
    for w in order:
        wid = w["widget"]
        b = base_output(w)
        ci = CH.index(DRIVER.get(wid, "idle"))
        best_c, best_val, best_d = None, -1e18, 0.0
        for c in free:
            if wmask is not None and not wmask.get(wid, (True,))[0]:
                pass
            x, y = c
            mult, pair = 1.0, 0.0
            lift = 0.0
            for dx, dy in NB4:
                o = occ.get((x + dx, y + dy))
                if o is None:
                    continue
                mult += NEIGHBOR_BONUS
                pb = PAIR_BONUS.get(tuple(sorted((wid, o[2]))), 0.0)
                pair += pb
                lift += o[0] * (NEIGHBOR_BONUS + pb)   # 抬升已有邻居
            d = b * (mult + pair) + lift
            v = val + coef[ci] * d
            if v > best_val:
                best_val, best_c, best_d = v, c, d
        cand = dict(w); cand["x"], cand["y"] = best_c
        placed.append(cand)
        occ[best_c] = (b, ci, wid)
        free.discard(best_c)
        val = best_val
    return placed, val


# ============================== 3) BBO 外层 ==============================
def bbo(widgets, weights, norm, pps, budget=800, seed=1):
    rnd = random.Random(seed)
    by_id = {w["id"]: w for w in widgets}
    ids = list(by_id)

    def run(perm):
        ws, v = decode([by_id[i] for i in perm], weights, norm, pps)
        return v, ws, perm

    best_v, best_ws, best_p = -1e18, None, None
    for _ in range(100):                       # 初始化：100 个随机顺序取优
        p = ids[:]; rnd.shuffle(p)
        v, ws, pp = run(p)
        if v > best_v:
            best_v, best_ws, best_p = v, ws, pp
    cur_v, cur_ws, cur_p = best_v, best_ws, best_p
    radius, succ, evals = max(2, len(ids) // 4), 0, 100

    while evals < budget:
        r = rnd.random(); p = cur_p[:]
        if r < 0.15:
            rnd.shuffle(p)                                   # RS
        elif r < 0.60:
            i, j = rnd.sample(range(len(p)), 2)               # 交换
            p[i], p[j] = p[j], p[i]
        else:
            i = rnd.randrange(len(p))                          # 信任域插入
            j = max(0, min(len(p) - 1, i + rnd.randint(-radius, radius)))
            p.insert(j, p.pop(i))
        v, ws, pp = run(p); evals += 1
        if v > cur_v:
            cur_v, cur_ws, cur_p = v, ws, pp
            if v > best_v:
                best_v, best_ws, best_p = v, ws, pp
            succ += 1
            if succ >= 3:
                radius = min(len(ids), radius + 1); succ = 0
        else:
            radius = max(2, radius - 1)
            if rnd.random() < 0.02:
                cur_v, cur_ws, cur_p = v, ws, pp
    return best_v, best_ws


def polish(ws, weights, norm, pps):
    """对格子再做一轮交换爬山"""
    ws = [dict(w) for w in ws]
    cur = score(ws, weights, norm, pps)[0]
    improved = True
    while improved:
        improved = False
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                a = (ws[i]["x"], ws[i]["y"]); b = (ws[j]["x"], ws[j]["y"])
                ws[i]["x"], ws[i]["y"], ws[j]["x"], ws[j]["y"] = b[0], b[1], a[0], a[1]
                v = score(ws, weights, norm, pps)[0]
                if v > cur + 1e-12:
                    cur, improved = v, True
                else:
                    ws[i]["x"], ws[i]["y"], ws[j]["x"], ws[j]["y"] = a[0], a[1], b[0], b[1]
    return cur, ws


# ============================== 输出 ==============================
def render(ws):
    g = [["." for _ in range(COLS)] for _ in range(ROWS)]
    for w in ws:
        if 0 <= w["x"] < COLS and 0 <= w["y"] < ROWS:
            g[w["y"]][w["x"]] = SHORT.get(w["widget"], "??")
    out = ["     x0    x1    x2    x3"]
    for y in range(ROWS):
        out.append(f"y{y}   " + "  ".join(f"{c:<5}" for c in g[y]))
    return "\n".join(out)


def move_list(old, new):
    oldc = {w["id"]: (w["x"], w["y"]) for w in old}
    return [(w["widget"], oldc[w["id"]], (w["x"], w["y"]))
            for w in new if oldc.get(w["id"]) and oldc[w["id"]] != (w["x"], w["y"])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", default=None)
    ap.add_argument("--no-pocket", action="store_true")
    ap.add_argument("--objective", default="balanced",
                    choices=["idle", "click", "typing", "obol", "balanced", "all"])
    ap.add_argument("--budget", type=int, default=800, help="每目标评估次数")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--wps", type=float, default=1.56e41)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    ws0 = load_widgets(args.save, include_pocket=not args.no_pocket)
    pocket = sum(1 for w in ws0 if w["pocket"])
    print(f"读入 {len(ws0)} 台组件（其中 {pocket} 台来自 Warp Pocket）")
    print("当前棋盘：")
    print(render(ws0))
    ch0 = channels(ws0)
    norm = {k: (v or 1.0) for k, v in ch0.items()}
    print("当前：idle={:.4g} click={:.4g} typing={:.4g} obol={:.4g}".format(
        ch0["idle"], ch0["click"], ch0["typing"], ch0["obol"]))
    print("连接面积排序：", " > ".join(f"{w['widget']}" for w in order_by_area(ws0)[:6]), "...")

    objs = (["idle", "click", "typing", "obol", "balanced"]
            if args.objective == "all" else [args.objective])
    result = {}
    for obj in objs:
        w = PRESETS[obj]
        pool = []
        for r in range(args.runs):
            v, ws = bbo(ws0, w, norm, args.wps, budget=args.budget, seed=r + 1)
            v, ws = polish(ws, w, norm, args.wps)
            pool.append((v, ws))
        pool.sort(key=lambda t: -t[0])
        seen, top = set(), []
        for v, ws in pool:
            sig = tuple(sorted((x["widget"], x["x"], x["y"]) for x in ws))
            if sig in seen:
                continue
            seen.add(sig); top.append((v, ws))
            if len(top) >= args.topk:
                break
        result[obj] = [{"score": round(v, 6),
                        "widgets": [{k: x[k] for k in ("widget", "x", "y")} for x in ws]}
                       for v, ws in top]

        print(f"\n===== {obj} =====")
        for i, (v, ws) in enumerate(top, 1):
            c = channels(ws)
            print(f" #{i:<2} idle={c['idle']:.3g} click={c['click']:.3g} "
                  f"typing={c['typing']:.3g} obol={c['obol']:.3g}")
        v, best = top[0]
        print(render(best))
        mv = move_list(ws0, best)
        if mv:
            print("移动（组件: 旧格 → 新格；x=列 0-3，y=行 0-6）：")
            for name, o, n in mv:
                print(f"  {name:<14} ({o[0]},{o[1]}) → ({n[0]},{n[1]})")

    if args.json:
        json.dump(result, io.open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"\n已写入 {args.json}")


if __name__ == "__main__":
    main()
