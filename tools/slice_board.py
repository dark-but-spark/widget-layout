#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把游戏截图按棋盘网格切片，存成 assets/tiles/<组件>.png（用于渲染时贴真实贴图）

    python tools/slice_board.py --shot assets/shot.png --rect 150,90,360,750 \
        --cols 4 --rows 7 --out assets/tiles

`--rect` 是棋盘在截图里的像素区域 (x, y, w, h)。切片按行列均分，
再用当前存档的「位置 → 组件」映射给每张图命名（同种组件保留最清晰的一张）。
"""
from __future__ import annotations

import argparse
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wlayout import save  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", required=True)
    ap.add_argument("--rect", required=True, help="x,y,w,h（棋盘区域像素）")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--rows", type=int, default=7)
    ap.add_argument("--out", default="assets/tiles")
    ap.add_argument("--save", default=None)
    ap.add_argument("--pad", type=float, default=0.06, help="每格内缩比例（避开圆角边）")
    ap.add_argument("--preview", default="assets/tiles_preview.png")
    ap.add_argument("--grid-preview", default="assets/grid_overlay.png",
                    help="把网格画在截图上，方便检查 --rect 是否对齐")
    args = ap.parse_args()

    from PIL import Image

    x, y, w, h = [int(v) for v in args.rect.split(",")]
    shot = Image.open(args.shot).convert("RGB")
    board = board_map(args.save)          # (x, y) -> kind

    cw, ch = w / args.cols, h / args.rows
    os.makedirs(args.out, exist_ok=True)
    saved = {}
    tiles = []
    for gy in range(args.rows):
        for gx in range(args.cols):
            kind = board.get((gx, gy))
            if not kind:
                continue
            px = int(x + gx * cw + cw * args.pad)
            py = int(y + gy * ch + ch * args.pad)
            pw = int(cw * (1 - 2 * args.pad))
            ph = int(ch * (1 - 2 * args.pad))
            im = shot.crop((px, py, px + pw, py + ph))
            tiles.append((kind, im))
            # 同种组件取面积最大的那张
            if kind not in saved or pw * ph > saved[kind][0]:
                saved[kind] = (pw * ph, im)

    for kind, (_area, im) in saved.items():
        im.save(os.path.join(args.out, f"{kind}.png"))
    print(f"切出 {len(tiles)} 格，覆盖 {len(saved)} 种组件 → {args.out}")
    print("  " + ", ".join(sorted(saved)))

    if args.grid_preview:
        from PIL import ImageDraw
        gp = shot.copy()
        dr = ImageDraw.Draw(gp)
        for i in range(args.cols + 1):
            dr.line([(x + i * cw, y), (x + i * cw, y + h)], fill="#00A0FF", width=2)
        for j in range(args.rows + 1):
            dr.line([(x, y + j * ch), (x + w, y + j * ch)], fill="#00A0FF", width=2)
        gp.save(args.grid_preview)
        print("网格预览（对齐检查）：", args.grid_preview)

    if args.preview and tiles:
        cols = 6
        rows_n = (len(tiles) + cols - 1) // cols
        th = 96
        tw = max(1, int(th * (tiles[0][1].width / max(1, tiles[0][1].height))))
        sheet = Image.new("RGB", (cols * (tw + 6), rows_n * (th + 18)), "white")
        from PIL import ImageDraw
        dr = ImageDraw.Draw(sheet)
        for i, (kind, im) in enumerate(tiles):
            cx, cy = (i % cols) * (tw + 6), (i // cols) * (th + 18)
            sheet.paste(im.resize((tw, th)), (cx, cy))
            dr.text((cx + 2, cy + th + 3), kind[:16], fill="black")
        sheet.save(args.preview)
        print("预览：", args.preview)
    return 0


def board_map(save_path: str | None) -> dict[tuple[int, int], str]:
    board = save.load_board(save_path)
    out = {}
    for w in board.placed():
        for j in range(w.h):
            for i in range(w.w):
                out[(w.x + i, w.y + j)] = w.kind
    return out


if __name__ == "__main__":
    sys.exit(main())
