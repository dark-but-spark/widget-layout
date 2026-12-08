#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 game.js 提取转生节点（限定窗口正则，毫秒级）→ data/ascension.json

只做两件事：
  1) 找出所有 lifetime:"blueprint" 且带 widgetId/sourceId 的节点（= 转生解锁的组件升级）
  2) 记录每个节点的 cat / max / parents（用于判断是否只能二选一）
"""
from __future__ import annotations

import io
import os
import json
import os
import re
import sys

GAME = os.environ.get("WIDGET_IDLE_GAME_JS", "game.js")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "ascension.json")
WINDOW = 200_000        # jC 表约 40KB，留足余量


def main() -> int:
    src = io.open(GAME, encoding="utf-8", newline="").read()
    i = src.find('jC=[{id:"root"')
    if i < 0:
        raise SystemExit("找不到 jC")
    blk = src[i:i + WINDOW]

    # 用宽松正则抓每个节点，再逐字段取（避免整表解析）
    nodes = {}
    for m in re.finditer(r'\{id:"(\w+)",cat:"(\w+)",file:"([^"]*)"', blk):
        nid, cat, fl = m.group(1), m.group(2), m.group(3)
        tail = blk[m.end():m.end() + 600]
        # 只取到下一个 {id:" 之前
        nxt = tail.find('{id:"')
        seg = tail[:nxt] if nxt > 0 else tail
        def pick(pat, default=None):
            mm = re.search(pat, seg)
            return mm.group(1) if mm else default
        nodes[nid] = {
            "cat": cat, "file": fl,
            "parents": re.findall(r'"(\w+)"', pick(r'parents:\[([^\]]*)\]', "")),
            "max": pick(r'max:(\d+)'),
            "lifetime": pick(r'lifetime:"(\w+)"'),
            "widgetId": pick(r'widgetId:"(\w+)"'),
            "sourceId": pick(r'sourceId:"(\w+)"'),
        }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(nodes, ensure_ascii=False, indent=1))
    bp = {k: v for k, v in nodes.items() if v.get("widgetId") and v.get("sourceId")}
    print(f"节点 {len(nodes)} 个，其中解锁组件升级 {len(bp)} 个 → {os.path.basename(OUT)}")
    for k, v in bp.items():
        print(f"  {k:24} → {v['widgetId']}.{v['sourceId']}  (cat={v['cat']}, lifetime={v['lifetime']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
