#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从旧版 game.js（3.13.37）里提取组件定义表 ZJ → data/widgets.json

只做数据提取，不改游戏文件。用法:
    python tools/extract_defs.py path/to/game.js
"""
from __future__ import annotations
import io
import json
import os
import sys

GAME_DEFAULT = os.environ.get("WIDGET_IDLE_GAME_JS", "game.js")
OUT_DEFAULT = os.path.join(os.path.dirname(__file__), "..", "data", "widgets.json")


# ------------------------------------------------------------------ JS 字面量解析
class P:
    def __init__(self, s):
        self.s, self.i = s, 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n,:":  # ',' 也当作分隔符
            self.i += 1

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c in "\"'":
            return self.string()
        if self.s.startswith("true", self.i):
            self.i += 4; return True
        if self.s.startswith("false", self.i):
            self.i += 5; return False
        if self.s.startswith("null", self.i):
            self.i += 4; return None
        if self.s.startswith("undefined", self.i):
            self.i += 9; return None
        return self.number()

    def number(self):
        st = self.i
        while self.i < len(self.s) and self.s[self.i] in "+-.0123456789eE":
            self.i += 1
        txt = self.s[st:self.i]
        try:
            return int(txt) if txt.lstrip("+-").isdigit() else float(txt)
        except ValueError:
            return 0

    def string(self):
        q = self.s[self.i]; self.i += 1
        out = []
        while self.i < len(self.s) and self.s[self.i] != q:
            ch = self.s[self.i]
            if ch == "\\":
                self.i += 1
                e = self.s[self.i]
                if e in "\"'\\/":
                    out.append(e)
                elif e == "n":
                    out.append("\n")
                elif e == "t":
                    out.append("\t")
                elif e == "u":
                    out.append(chr(int(self.s[self.i + 1:self.i + 5], 16))); self.i += 4
                elif e == "x":
                    out.append(chr(int(self.s[self.i + 1:self.i + 3], 16))); self.i += 2
                else:
                    out.append(e)
            else:
                out.append(ch)
            self.i += 1
        self.i += 1
        return "".join(out)

    def key(self):
        self.ws()
        if self.s[self.i] in "\"'":
            return self.string()
        st = self.i
        while self.i < len(self.s) and (self.s[self.i].isalnum() or self.s[self.i] in "_$"):
            self.i += 1
        return self.s[st:self.i]

    def obj(self):
        self.i += 1
        d = {}
        while True:
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                return d
            k = self.key()
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ":":
                self.i += 1
            d[k] = self.value()

    def arr(self):
        self.i += 1
        a = []
        while True:
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return a
            a.append(self.value())


def extract(src: str):
    i = src.find("ZJ=[")
    if i < 0:
        raise SystemExit("找不到 ZJ=[ 定义")
    j = i + 3
    depth = 0
    k = j
    while k < len(src):
        c = src[k]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                break
        elif c in "\"'":
            q = c; k += 1
            while k < len(src) and src[k] != q:
                if src[k] == "\\":
                    k += 1
                k += 1
        k += 1
    return P(src[j:k + 1]).value()


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else GAME_DEFAULT
    out = sys.argv[2] if len(sys.argv) > 2 else OUT_DEFAULT
    src = io.open(path, encoding="utf-8", newline="").read()
    table = extract(src)
    keep = {}
    for w in table:
        keep[w["id"]] = {
            "name": w.get("name"),
            "shortName": w.get("shortName"),
            "description": w.get("description"),
            "category": w.get("category"),
            "baseCost": w.get("baseCost"),
            "costMultiplier": w.get("costMultiplier"),
            "levelCostScale": w.get("levelCostScale"),
            "ascendedBaseCost": w.get("ascendedBaseCost"),
            "baseProduction": w.get("baseProduction"),
            "width": w.get("width", 1),
            "height": w.get("height", 1),
            "displayOrder": w.get("displayOrder"),
            "specialUpgrades": [
                {k: s.get(k) for k in ("id", "name", "description", "effectValue",
                                       "requiredLevel", "requiredMark", "requires",
                                       "cost")}
                for s in (w.get("specialUpgrades") or [])
            ],
        }
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(json.dumps(keep, ensure_ascii=False, indent=1))
    print(f"提取 {len(keep)} 个组件 → {out}")
    for wid, w in keep.items():
        print(f"  {wid:16} base={w['baseProduction']:<8} {w['width']}x{w['height']} "
              f"specials={len(w['specialUpgrades'])}")


if __name__ == "__main__":
    main()
