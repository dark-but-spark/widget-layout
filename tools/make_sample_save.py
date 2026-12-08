#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成脱敏的「示例存档」→ data/sample_save.json

用途：没装游戏的人也能跑通全部命令（仓库自带的 fixture），
      单元测试在没有真实存档时用它。

内容全部是合成数据，不含任何个人存档信息。
"""
from __future__ import annotations

import io
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "sample_save.json")
NOW = 1_700_000_000_000          # 固定时间戳，保证可复现


def widget(wid, kind, x, y, level=20, mark=3, specials=()):
    return {"instanceId": f"{kind}-{wid}", "widgetId": kind, "level": level, "mark": mark,
            "position": {"x": x, "y": y}, "specialUpgrades": list(specials),
            "customData": {}}


def main() -> int:
    state = {
        "placedWidgets": [
            widget("a", "clock", 0, 0, level=20, mark=3),
            widget("b", "water", 1, 0, level=20, mark=3, specials=["water_heater"]),
            widget("c", "clipboard", 2, 0, level=20, mark=3),
            widget("d", "nut_cutter", 0, 2, level=20, mark=3),
            widget("e", "loading_bar", 1, 2, level=20, mark=3),
        ],
        "riftWidgets": [],
        "upgrades": {
            "gridRows": 7,
            "doctrineLevels": {"workshop": {"level": 50}, "synergy": {"level": 40},
                               "attunement": {"level": 20}, "flow": {"level": 0}},
            "purchasedGlobals": ["warp_coins", "warp_tincture"],
            "jewelAttachedTo": None, "autoCursorOwned": False,
            "dormantCovenants": [], "ownedAgitators": [],
        },
        "settings": {"colorPalette": "mako", "darkMode": False,
                     "globalInputEnabled": True, "weatherUnit": "C"},
        "ascension": {"version": 1, "recoveries": ["root", "warp_echo"],
                      "salvageLevels": {"warp_echo": 1, "skilled_hands": 1}},
        "historyDaily": [
            {"timestamp": NOW - 3600_000 * (12 - i), "widgets": 1e21 * (1 + i * 0.1),
             "wps": 1e20 * (1 + i * 0.12), "wpsPassive": 7e19 * (1 + i * 0.1),
             "wpsActive": 3e19 * (1 + i * 0.15)} for i in range(12)
        ],
        "historyLongTerm": [
            {"date": f"2026-11-{20 + i:02d}", "avgWps": 1e20 * (1 + i * 0.2),
             "peakWps": 2e20 * (1 + i * 0.2), "totalEarned": 8e24 * (1 + i * 0.3),
             "itemsBought": 10 + i * 3, "activeMs": 3.6e7 * (0.8 + i * 0.05),
             "avgPassiveWps": 7e19 * (1 + i * 0.2), "avgActiveWps": 3e19 * (1 + i * 0.2),
             "avgWpsByWidget": {"clock": 4e19 * (1 + i * 0.2),
                                "water": 2e19 * (1 + i * 0.2),
                                "clipboard": 1.5e19 * (1 + i * 0.2),
                                "nut_cutter": 1.2e19 * (1 + i * 0.2),
                                "loading_bar": 0.8e19 * (1 + i * 0.2)}}
            for i in range(6)
        ],
        "statsIncome": {"byWidget": {
            "clock": {"mantissa": 4.0, "exponent": 19},
            "water": {"mantissa": 2.0, "exponent": 19},
            "clipboard": {"mantissa": 1.5, "exponent": 19},
            "nut_cutter": {"mantissa": 1.2, "exponent": 19},
            "loading_bar": {"mantissa": 0.8, "exponent": 19},
        }, "passive": {"mantissa": 7.0, "exponent": 19},
            "active": {"mantissa": 3.0, "exponent": 19}},
        "statsWidgetStats": {
            "clock": {"minuteAlignments": 120, "hourAlignments": 4, "overwinds": 3},
            "water": {"pellets": 40, "treatsEaten": 12, "dives": 5},
            "clipboard": {"pagesPrinted": 60, "faxesSent": 20, "jobsFinished": 8},
            "nut_cutter": {"platesCut": 900, "feedHits": 80, "heatGauges": 30},
            "loading_bar": {"loadsFinished": 25, "loadsFailed": 3, "stalls": 55},
            "desk": {"longestSessionMs": 7.2e6, "hour:20": 3.6e6, "hour:21": 2.4e6},
            "warp": {"obolsGained": 40, "obolsCaught": 22, "sky:veiled": 30, "sky:seeping": 10},
        },
        "statsLifetimeWidgetStats": {
            "clock": {"minuteAlignments": 600, "hourAlignments": 20, "overwinds": 15},
            "nut_cutter": {"platesCut": 4500, "feedHits": 400},
            "clipboard": {"pagesPrinted": 300, "faxesSent": 100},
            "water": {"pellets": 200, "dives": 25},
            "loading_bar": {"loadsFinished": 120},
        },
        "statsSlotTenure": {},
        "statsPlaytimeMs": 7.2e6,
        "statsLifetimeProduced": {"mantissa": 6.0, "exponent": 23},
        "statsPeakWps": 3.0e20,
        "statsSpending": {"total": 1.0e22, "widgetsBought": 5, "upgradesBought": 3},
        "cursorSweepPx": 4.0e6,
        "savedTotalWpS": 1.2e20,
        "savedSteadyWpS": 7.0e19,
        # 与真实存档无关的占位项（部分命令会读）
        "achievements": {"unlocked": [], "progress": {}},
        "notes": {}, "coupons": {}, "seenShopItems": [], "worksTutorial": {},
        "verbLog": {}, "manualDiscoveries": {}, "songWear": {},
        "chamberTreat": {"pending": None, "queued": []},
        "warpSeed": {"tainted": {}, "carried": 0, "deposited": 0},
    }
    payload = {"version": 0, "savedAt": NOW, "state": state}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(payload, ensure_ascii=False, indent=1))
    print(f"示例存档 → {OUT}（{os.path.getsize(OUT)} B）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
