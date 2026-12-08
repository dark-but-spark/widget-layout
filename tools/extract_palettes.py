#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从旧版 game.js 提取配色板 Wme（12 套 × colors/colorsDark）→ data/palettes.json"""
from __future__ import annotations

import io
import os
import json
import os
import re
import sys

GAME = os.environ.get("WIDGET_IDLE_GAME_JS", "game.js")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "palettes.json")


def main() -> int:
    src = io.open(GAME, encoding="utf-8", newline="").read()
    i = src.find("Wme={mako:")
    if i < 0:
        raise SystemExit("找不到配色板定义")
    depth = 0
    k = i + 4
    while k < len(src):
        c = src[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
        elif c in "\"'":
            q = c
            k += 1
            while k < len(src) and src[k] != q:
                if src[k] == "\\":
                    k += 1
                k += 1
        k += 1
    blk = src[i + 4:k + 1]
    out = {}
    for m in re.finditer(r"(\w+):\{id:\"(\w+)\",name:\"([^\"]*)\",description:\"([^\"]*)\","
                         r"colors:\[([^\]]*)\],colorsDark:\[([^\]]*)\]", blk):
        key, pid, name, desc, cols, dark = m.groups()
        out[key] = {
            "id": pid,
            "name": name,
            "description": desc,
            "colors": [c.strip('"') for c in re.findall(r'#[0-9a-fA-F]{3,8}', cols)],
            "colors_dark": [c.strip('"') for c in re.findall(r'#[0-9a-fA-F]{3,8}', dark)],
        }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"提取 {len(out)} 套配色 → {OUT}")
    for k, v in out.items():
        print(f"  {k:12} {v['colors'][0]} … {v['colors'][-1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
