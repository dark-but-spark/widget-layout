#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""后台频率采样器：读存档里的计数器，算出「你实际多久做一次某事」

游戏把每种交互的事件计数写在存档里（`statsWidgetStats`），存档会周期性刷新，
所以只要**定时读存档 + 求差**，就得到真实的操作频率 —— 不改游戏、不注入。

用法：
    python tools/watch.py                      # 每 20 秒采样一次，写到 out/watch.csv
    python tools/watch.py --interval 10 --out out/watch.csv
    python tools/watch.py --once               # 采一次就退出（用于 cron/计划任务）

输出的 CSV 每行 = 一次采样，列是各计数器的「最近区间频率（次/小时）」。
另外会写 out/watch_latest.json，供 `wlayout.cli watch` 读取。
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:                                    # 复用主工程的自动识别
    from wlayout.save import save_root as _save_root, slot_path as _slot_path
except Exception:                       # 独立运行时退化到默认路径
    _save_root = None
    _slot_path = None
ROOT = _save_root() if _save_root else os.path.join(
    os.environ.get("APPDATA", ""), "widget-idle-save-data", "game-saves-v1")

# 关心的计数器（计数名 → 所属组件）
COUNTERS = {
    "nut_cutter": ["platesCut", "feedHits", "heatGauges"],
    "char_crusher": ["charsCrushed", "mojibake", "heavyMojibake", "ordersFinished"],
    "clock": ["minuteAlignments", "hourAlignments", "overwinds"],
    "water": ["pellets", "petted", "treatsEaten", "dives", "waterChanges"],
    "pomodoro": ["tripsCompleted", "tripsAbandoned"],
    "clipboard": ["pagesPrinted", "faxesSent", "jobsFinished"],
    "load": ["deviations"],
    "dino": ["jumps", "runs", "coins", "obstacles"],
    "screen_time": ["collects", "reactionsIgnited", "reactionShots"],
    "weather": ["catches", "balloonPokes"],
    "loading_bar": ["stalls", "loadsFinished", "loadsFailed"],
    "warp_machine": ["pulls"],
    "warp_salve": ["cures"],
    "chamber": ["merges"],
    "warp": ["obolsGained", "obolsCaught", "obolsSpent", "touches"],
}


def slot_path(key: str) -> str:
    if _slot_path:
        return _slot_path(key)
    b = base64.urlsafe_b64encode(key.encode()).decode().rstrip("=")
    return os.path.join(ROOT, b + ".json")


def read_state() -> dict | None:
    try:
        with io.open(slot_path("game-storage-new-active-slot"), encoding="utf-8") as fh:
            active = json.load(fh)["activeSlotId"]
        with io.open(slot_path("game-storage-new-" + active), encoding="utf-8") as fh:
            return json.load(fh).get("state", {})
    except Exception:
        return None


def snapshot(st: dict) -> dict:
    """把关心的计数器摊平成 {widget.counter: value}"""
    out = {}
    stats = st.get("statsWidgetStats") or {}
    for widget, keys in COUNTERS.items():
        counters = stats.get(widget) or {}
        for k in keys:
            v = counters.get(k)
            if isinstance(v, (int, float)):
                out[f"{widget}.{k}"] = float(v)
    # 天气分布也记下来（sky:* 是累计计数）
    for k, v in (stats.get("warp") or {}).items():
        if isinstance(k, str) and k.startswith("sky:") and isinstance(v, (int, float)):
            out[f"warp.{k}"] = float(v)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=20.0)
    ap.add_argument("--out", default="out/watch.csv")
    ap.add_argument("--latest", default="out/watch_latest.json")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--max-samples", type=int, default=0, help="0 = 不停")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    st = read_state()
    if st is None:
        raise SystemExit("读不到存档（游戏没启动？存档路径变了？）")
    prev = snapshot(st)
    prev_t = time.time()
    header = ["ts", "elapsed_s"] + [f"rate:{k}" for k in sorted(prev)]
    if not os.path.exists(args.out):
        with io.open(args.out, "w", encoding="utf-8", newline="") as fh:
            import csv
            csv.writer(fh).writerow(header)
    print(f"开始采样：每 {args.interval:.0f}s 一次 → {args.out}（Ctrl+C 退出）")
    samples = 0
    try:
        while True:
            time.sleep(args.interval)
            st = read_state()
            if st is None:
                continue
            cur = snapshot(st)
            now = time.time()
            dt = max(1e-6, now - prev_t)
            rates = {}
            for k, v in cur.items():
                if k in prev:
                    d = v - prev[k]
                    rates[k] = max(0.0, d) / dt * 3600.0
            prev, prev_t = cur, now
            samples += 1
            with io.open(args.out, "a", encoding="utf-8", newline="") as fh:
                import csv
                w = csv.writer(fh)
                w.writerow([int(now), round(dt, 1)] + [round(rates.get(k, 0.0), 4)
                                                       for k in sorted(rates)])
            hot = sorted(((k, r) for k, r in rates.items() if r > 0),
                         key=lambda t: -t[1])[:6]
            print(f"[{time.strftime('%H:%M:%S')}] +{dt:.0f}s  "
                  + "  ".join(f"{k.split('.')[-1]}={r:.0f}/h" for k, r in hot))
            payload = {"ts": int(now), "elapsed_s": round(dt, 1),
                       "rates": rates, "totals": cur}
            with io.open(args.latest, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=1)
            if args.once or (args.max_samples and samples >= args.max_samples):
                break
    except KeyboardInterrupt:
        print("\n已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
