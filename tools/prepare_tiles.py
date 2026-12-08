#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把生成的贴图处理成渲染用的规格：抠掉近白背景 + 缩到指定长边 + 优化 PNG

    python tools/prepare_tiles.py                 # 处理 assets/tiles（原件备份到 assets/tiles_orig）
    python tools/prepare_tiles.py --size 512 --tol 18
    python tools/prepare_tiles.py --keep-bg       # 只缩放，不抠背景
    python tools/prepare_tiles.py --dry-run       # 只报告会做什么

为什么这么做：
  · 16 张 1536~2660px 的图合计 ~36MB，渲染时反正要压到格子里，缩到 512 长边体积约 1/10；
  · 生成的图是暖白底，直接铺满格子会盖掉渲染器画的卡片底色；抠成 alpha 后卡片质感能透出来。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys

SENTINEL = (255, 0, 255)


def process(path: str, out_path: str, size: int, tol: int, keep_bg: bool) -> tuple[int, int, float]:
    from PIL import Image, ImageDraw, ImageFilter

    im = Image.open(path).convert("RGBA")
    w, h = im.size

    if not keep_bg:
        # ① 在副本上泛洪填充背景 → 哨兵色（不改原图 RGB，避免透明区变品红）
        mask = im.convert("RGB").copy()
        for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            if mask.getpixel(corner) == SENTINEL:
                continue
            ImageDraw.floodfill(mask, corner, SENTINEL, thresh=tol)
        # ② 哨兵 → alpha 0；其余 255
        alpha = Image.new("L", im.size, 255)
        src, ap = mask.load(), alpha.load()
        for y in range(h):
            for x in range(w):
                if src[x, y] == SENTINEL:
                    ap[x, y] = 0
        # ③ 只对 alpha 做 0.6px 羽化（别把整幅抹糊）
        alpha = alpha.filter(ImageFilter.GaussianBlur(0.6))
        im.putalpha(alpha)
        # ④ 透明区的 RGB 统一刷成白色，任何按预乘处理的渲染器都不会发黑
        white = Image.new("RGB", im.size, (255, 255, 255))
        white.putalpha(alpha)
        im = Image.composite(im, white.convert("RGBA"), alpha)

    if size and max(im.size) > size:
        scale = size / max(im.size)
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))),
                       Image.LANCZOS)

    im.save(out_path, optimize=True)
    return im.size[0], im.size[1], os.path.getsize(out_path) / 1024 / 1024


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="assets/tiles")
    ap.add_argument("--backup", default="assets/tiles_orig")
    ap.add_argument("--size", type=int, default=512, help="长边像素（0 = 不缩放）")
    ap.add_argument("--tol", type=int, default=18, help="背景容差（0-255 越大抠得越狠）")
    ap.add_argument("--keep-bg", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    d = args.dir
    files = [f for f in sorted(os.listdir(d)) if f.lower().endswith(".png")]
    if not files:
        raise SystemExit(f"{d} 里没有 png")
    if not os.path.isdir(args.backup):
        os.makedirs(args.backup, exist_ok=True)
    total_before = total_after = 0.0
    for f in files:
        p = os.path.join(d, f)
        total_before += os.path.getsize(p) / 1024 / 1024
        bak = os.path.join(args.backup, f)
        if not os.path.exists(bak):
            if args.dry_run:
                print(f"  [dry] backup {f}")
            else:
                shutil.copy2(p, bak)
        src = bak if os.path.exists(bak) else p
        if args.dry_run:
            from PIL import Image
            im = Image.open(src)
            print(f"  [dry] {f:22} {im.size[0]}x{im.size[1]} → 长边 {args.size}")
            continue
        w, h, mb = process(src, p, args.size, args.tol, args.keep_bg)
        total_after += mb
        print(f"  {f:22} → {w}x{h}  {mb:5.2f} MB")

    if not args.dry_run:
        print(f"\n合计 {total_before:.1f} MB → {total_after:.1f} MB"
              f"（{total_after / max(1e-9, total_before) * 100:.0f}%）；原件在 {args.backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
