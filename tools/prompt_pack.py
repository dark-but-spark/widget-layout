#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提示词包：把 data/prompts.json 组合成可直接粘贴/批量的提示词

    python tools/prompt_pack.py                 # 打印 Markdown（默认）
    python tools/prompt_pack.py --format md --out docs/PROMPTS.md
    python tools/prompt_pack.py --format json --out assets/prompts_full.json
    python tools/prompt_pack.py --format csv  --out assets/prompts.csv
    python tools/prompt_pack.py --only nut_cutter,water
    python tools/prompt_pack.py --sheet          # 出一张“全组件总览图”的提示词
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "prompts.json")


def load() -> dict:
    with io.open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


def compose(pack: dict, w: dict) -> str:
    st = pack["style"]
    return f"{w['subject_en']}. {st['common_en']}. Aspect ratio {w['aspect']}. {st['negative_en']}"


def sheet_prompt(pack: dict) -> str:
    st = pack["style"]
    items = "; ".join(f"{i+1}) {w['subject_en']}" for i, w in enumerate(pack["widgets"]))
    return (
        "a tidy 4x4 grid of 16 separate object illustrations on individual rounded white cards, "
        "even spacing, identical lighting and camera angle for every card, no borders between cells. "
        f"The 16 objects, left-to-right, top-to-bottom: {items}. "
        f"{st['common_en']}. Aspect ratio 1:1. {st['negative_en']}"
    )


def to_markdown(pack: dict, only: list[str] | None) -> str:
    st = pack["style"]
    lines = ["# 组件贴图提示词（按模块含义生成）", ""]
    lines.append("> 目标：生成 16 张棋子图，文件名即组件 id，放进 `assets/tiles/<id>.png`，"
                 "`render` 就会自动使用（见 `assets/tiles/README.md`）。")
    lines.append("")
    lines.append("## 统一风格块（每条提示词都已包含，改风格只改这里）")
    lines.append("")
    lines.append(f"- **风格**：`{st['common_en']}`")
    lines.append(f"- **负面**：`{st['negative_en']}`")
    lines.append(f"- **配色**：`{st['palette']}`（游戏内 12 套之一，和存档 `settings.colorPalette` 一致）")
    lines.append(f"- {st['notes_zh']}")
    lines.append("")
    lines.append("## 画布比例（必须匹配组件占格，否则贴上去会变形）")
    lines.append("")
    lines.append("| 组件 | 占格 | 生成比例 | 建议分辨率 |")
    lines.append("|---|---|---|---|")
    for w in pack["widgets"]:
        if only and w["kind"] not in only:
            continue
        res = {"1:1": "1024×1024", "1:2": "768×1536", "2:1": "1536×768",
               "1:3": "512×1536", "3:1": "1536×512"}.get(w["aspect"], "1024×1024")
        lines.append(f"| {w['name']}（{w['cn']}） | {w['size']} | {w['aspect']} | {res} |")
    lines.append("")
    lines.append("## 逐条提示词")
    for i, w in enumerate(pack["widgets"], 1):
        if only and w["kind"] not in only:
            continue
        lines.append("")
        lines.append(f"### {i}. `{w['kind']}` — {w['name']}（{w['cn']}，{w['size']}，{w['aspect']}）")
        if w.get("notes"):
            lines.append(f"> {w['notes']}")
        lines.append("")
        lines.append("**中文主体**")
        lines.append("")
        lines.append(f"`{w['subject_zh']}`")
        lines.append("")
        lines.append("**英文提示词（直接粘贴）**")
        lines.append("")
        lines.append("```text")
        lines.append(compose(pack, w))
        lines.append("```")
    lines.append("")
    lines.append("## 一次生成全部（总览图）")
    lines.append("")
    lines.append("想保证 16 张风格完全一致，可以先出一张 4×4 总览图再切：")
    lines.append("")
    lines.append("```text")
    lines.append(sheet_prompt(pack))
    lines.append("```")
    lines.append("")
    lines.append("## 安装")
    lines.append("")
    lines.append("```bash")
    lines.append("# 把生成的图按组件 id 命名放进 assets/tiles/")
    lines.append("cp ~/Downloads/nut_cutter.png assets/tiles/nut_cutter.png")
    lines.append("# 然后正常渲染（有贴图就自动用贴图）")
    lines.append('python -m wlayout.cli render --out out/board.png')
    lines.append("```")
    lines.append("")
    lines.append("> 透明背景优先（PNG alpha）；卡片底本身由渲染器画，所以图里不要带白色卡片边框。")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="md", choices=["md", "json", "csv"])
    ap.add_argument("--out")
    ap.add_argument("--only")
    ap.add_argument("--sheet", action="store_true", help="只输出总览图提示词")
    args = ap.parse_args()

    pack = load()
    only = [s.strip() for s in args.only.split(",")] if args.only else None

    if args.sheet:
        text = sheet_prompt(pack)
    elif args.format == "md":
        text = to_markdown(pack, only)
    elif args.format == "json":
        rows = [{"kind": w["kind"], "name": w["name"], "cn": w["cn"], "size": w["size"],
                 "aspect": w["aspect"], "prompt": compose(pack, w)}
                for w in pack["widgets"] if not only or w["kind"] in only]
        text = json.dumps(rows, ensure_ascii=False, indent=1)
    else:
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(["kind", "name", "cn", "size", "aspect", "prompt", "negative"])
        for w in pack["widgets"]:
            if only and w["kind"] not in only:
                continue
            wr.writerow([w["kind"], w["name"], w["cn"], w["size"], w["aspect"],
                         compose(pack, w), pack["style"]["negative_en"]])
        text = buf.getvalue()

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        io.open(args.out, "w", encoding="utf-8").write(text)
        print(f"已写入 {args.out}（{len(text)} 字符）")
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
