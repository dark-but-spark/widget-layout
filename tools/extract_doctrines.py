#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提取教义(doctrine)配置 Mws.doctrines → data/doctrines.json"""
from __future__ import annotations
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_defs import P  # noqa: E402

GAME = os.environ.get("WIDGET_IDLE_GAME_JS", "game.js")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "doctrines.json")


def balanced(src: str, start: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    p = start
    while p < len(src):
        c = src[p]
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return p
        elif c in "\"'":
            q = c
            p += 1
            while p < len(src) and src[p] != q:
                if src[p] == "\\":
                    p += 1
                p += 1
        p += 1
    raise ValueError("unbalanced")


def main() -> None:
    src = io.open(GAME, encoding="utf-8", newline="").read()
    j = src.find("doctrines:[")
    if j < 0:
        raise SystemExit("找不到 doctrines:[")
    k = j + len("doctrines:")
    end = balanced(src, k, "[", "]")
    arr = P(src[k:end + 1]).value()
    out = {d["id"]: d for d in arr}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
    print("doctrines:", list(out))
    for d in arr:
        print(f"  {d['id']:12} perLevel={d.get('perLevelValue')} milestones={d.get('milestones')} "
              f"tail={d.get('tail')}")


if __name__ == "__main__":
    main()
