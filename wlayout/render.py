#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PNG 渲染：棋盘 + 协同连线 + 产出占比（matplotlib）"""
from __future__ import annotations

import os

from . import defs, model, optimizer
from .save import Board

def _mix(a: str, b: str, t: float) -> str:
    """两个 hex 颜色线性混合（t=0 → a，t=1 → b）"""
    a = a.lstrip("#"); b = b.lstrip("#")
    if len(a) == 3: a = "".join(c * 2 for c in a)
    if len(b) == 3: b = "".join(c * 2 for c in b)
    ra, ga, ba = (int(a[i:i + 2], 16) for i in (0, 2, 4))
    rb, gb, bb = (int(b[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t),
                              round(ba + (bb - ba) * t))


COLORS = {
    "idle": "#2E6F8E", "click": "#C0572B", "typing": "#7A4E9E",
    "obol": "#2F8F5B",
}
CH_CN = {"idle": "挂机", "click": "点击", "typing": "打字", "obol": "幻境符"}

# 游戏贴图（用 tools/grab_window.py + tools/slice_board.py 从游戏窗口切出来）
TILE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "tiles")
_SPRITES: dict[str, object] = {}
USE_SPRITES = [True]


FIT_MODE = ["cover"]     # cover=裁切填满(不变形) / contain=留白 / stretch=拉伸


def _content_bbox(img):
    """alpha 通道的内容框（去掉生成图四周的空白）"""
    if img.mode != "RGBA":
        return (0, 0, img.width, img.height)
    bbox = img.split()[-1].getbbox()
    return bbox or (0, 0, img.width, img.height)


def fit_sprite(img, target_aspect: float, mode: str = "cover"):
    """
    按目标长宽比处理贴图，**不拉伸**：
      cover   先把内容框裁出来，再按目标比例居中裁切（可能裁掉一点边缘）
      contain 内容整体缩进目标比例的画布里，多出来的地方留透明
      stretch 老行为：直接拉伸（会变形，不建议）
    """
    if img is None:
        return None
    if mode == "stretch" or target_aspect <= 0:
        return img
    from PIL import Image

    img = img.convert("RGBA")
    box = _content_bbox(img)
    body = img.crop(box)
    bw, bh = body.size
    if bw <= 0 or bh <= 0:
        return img

    if mode == "cover":
        # 在**原图坐标**里取「最大的目标比例矩形」，以内容中心为中心，并按边界夹紧。
        # 图的比例本来就对时（生成时就按格子比例出图），等于整张不裁。
        cx = (box[0] + box[2]) / 2
        cy = (box[1] + box[3]) / 2
        if img.width / img.height > target_aspect:     # 图太宽 → 裁左右
            cw = max(1, min(img.width, round(img.height * target_aspect)))
            ch = max(1, round(cw / target_aspect))
        else:                                          # 图太高 → 裁上下
            ch = max(1, min(img.height, round(img.width / target_aspect)))
            cw = max(1, round(ch * target_aspect))
        left = min(max(0, round(cx - cw / 2)), img.width - cw)
        top = min(max(0, round(cy - ch / 2)), img.height - ch)
        return img.crop((left, top, left + cw, top + ch))

    # contain：等比缩放到能放进目标比例的画布，四周留透明
    if bw / bh > target_aspect:
        cw, ch = bw, max(1, round(bw / target_aspect))
    else:
        cw, ch = max(1, round(bh * target_aspect)), bh
    canvas = Image.new("RGBA", (cw, ch), (255, 255, 255, 0))
    canvas.paste(body, ((cw - bw) // 2, (ch - bh) // 2), body)
    return canvas


def load_sprite(kind: str):
    """有贴图就用贴图，没有就返回 None（回退到卡片样式）"""
    if not USE_SPRITES[0]:
        return None
    if kind in _SPRITES:
        return _SPRITES[kind]
    path = os.path.join(TILE_DIR, f"{kind}.png")
    img = None
    if os.path.exists(path):
        try:
            from PIL import Image
            _im = Image.open(path)
            img = _im.convert("RGBA") if (_im.mode in ("RGBA", "LA", "P") or
                                          "transparency" in _im.info) else _im.convert("RGB")
        except Exception:
            img = None
    _SPRITES[kind] = img
    return img


CJK = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["font.sans-serif"] = CJK
    matplotlib.rcParams["axes.unicode_minus"] = False
    from matplotlib.patches import FancyArrowPatch, Rectangle
    return plt, Rectangle, FancyArrowPatch


def render_board(board: Board, params: model.Params, path: str, *,
                 title: str = "", observed: dict[str, float] | None = None,
                 show_shares: bool = True, sprites: bool = True,
                 palette: str | None = None, sprite_inset: float = 0.10,
                 fit: str = "cover") -> str:
    USE_SPRITES[0] = sprites
    FIT_MODE[0] = fit if fit in ("cover", "contain", "stretch") else "cover"
    pal_name = palette or board.palette
    ramp = defs.palette_colors(pal_name, board.dark)
    card_face = _mix(ramp[-1], "#FFFFFF", 0.86)
    card_edge = _mix(ramp[-2], "#FFFFFF", 0.55)
    ink = _mix(ramp[0], "#000000", 0.15)
    plt, Rectangle, FancyArrowPatch = _mpl()
    det = model.solve(board, params)
    sh = model.shares(det)

    ncols = 2 if show_shares else 1
    fig = plt.figure(figsize=(7.2 * ncols, 7.4), dpi=170)
    ax = fig.add_subplot(1, ncols, 1)

    ax.set_xlim(-0.15, board.cols + 0.15)
    ax.set_ylim(-0.15, board.rows + 0.15)
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.set_xticks(range(board.cols + 1))
    ax.set_yticks(range(board.rows + 1))
    ax.grid(color="#dfe6ec", linewidth=0.8, zorder=0)
    ax.set_xticklabels([])
    ax.set_yticklabels([])
    for s in ax.spines.values():
        s.set_color("#b9c6d2")

    # 协同连线
    for w in board.placed():
        for o in model.neighbors(board, w, True):
            if o.iid < w.iid:
                continue
            c = model.coupling(w.kind, o.kind)
            if c <= 0:
                continue
            ax.add_patch(FancyArrowPatch(
                (w.x + w.w / 2, w.y + w.h / 2), (o.x + o.w / 2, o.y + o.h / 2),
                arrowstyle="-", linewidth=0.8 + 5.0 * c, color="#E0A02C",
                alpha=0.35, zorder=1))

    # 组件
    total = sum(x.final for x in det.values())
    for w in board.placed():
        d = det[w.iid]
        ch = defs.CHANNEL.get(w.kind, "idle")
        face = COLORS.get(ch, "#888")
        share = d.final / max(1e-30, total) * 100
        from matplotlib.patches import FancyBboxPatch

        # 卡片底（贴图和图标都盖在它上面，所以背景抠成 alpha 后能透出卡片质感）
        ax.add_patch(FancyBboxPatch((w.x + 0.07, w.y + 0.11), w.w - 0.14, w.h - 0.14,
                                    boxstyle="round,pad=0,rounding_size=0.16",
                                    facecolor="#0000001A", edgecolor="none", zorder=2))
        ax.add_patch(FancyBboxPatch((w.x + 0.06, w.y + 0.06), w.w - 0.12, w.h - 0.12,
                                    boxstyle="round,pad=0,rounding_size=0.16",
                                    facecolor=card_face, edgecolor=card_edge,
                                    linewidth=1.0, zorder=3))

        sprite = load_sprite(w.kind)
        if sprite is not None:
            import numpy as np
            inset = sprite_inset
            target = (w.w - 2 * inset) / (w.h - 2 * inset)
            fitted = fit_sprite(sprite, target, FIT_MODE[0])
            # 传 RGBA 数组而不是 PIL 对象：matplotlib 对 PIL 图会丢 alpha，透明区变黑
            ax.imshow(np.asarray(fitted), extent=(w.x + inset, w.x + w.w - inset,
                                                  w.y + w.h - inset, w.y + inset),
                      zorder=3.5, interpolation="lanczos", aspect="auto")
        else:
            sz = min(w.w, w.h) * 0.42
            cx, cy = w.x + w.w / 2, w.y + w.h * 0.46
            accent = ramp[2 + (abs(hash(w.kind)) % 4)]
            ax.add_patch(FancyBboxPatch((cx - sz / 2, cy - sz / 2), sz, sz,
                                        boxstyle="round,pad=0,rounding_size=0.10",
                                        facecolor=accent, edgecolor="white",
                                        linewidth=1.0, alpha=0.95, zorder=4))
            ax.text(cx, cy, defs.SHORT.get(w.kind, w.kind[:3]), ha="center", va="center",
                    color="white", fontsize=7.5 + 2.2 * min(w.w, w.h), fontweight="bold",
                    zorder=5)
            ax.text(w.x + w.w / 2, w.y + w.h - 0.16, f"{share:.0f}%", ha="center",
                    va="center", color=ink, fontsize=7.4, zorder=5)
        ax.text(w.x + w.w / 2, w.y + 0.15,
                f"Lv{w.level} Mk{w.mark}  {share:.0f}%" if sprite is not None
                else f"Lv{w.level} Mk{w.mark}",
                ha="center", va="center", color=ink, fontsize=6.4, zorder=6,
                bbox=dict(boxstyle="round,pad=0.16", facecolor="#FFFFFFCC",
                          edgecolor="none"))

    ax.set_title(title or "当前布局", fontsize=13, pad=10, color=ink)

    if show_shares:
        ax2 = fig.add_subplot(1, ncols, 2)
        kinds = sorted(sh.items(), key=lambda t: -t[1])
        names = [defs.CN_NAME.get(k, k) for k, _ in kinds]
        vals = [v * 100 for _, v in kinds]
        ypos = range(len(kinds))
        ax2.barh(list(ypos), vals, color=[COLORS.get(defs.CHANNEL.get(k, "idle"), "#888")
                                          for k, _ in kinds], alpha=0.9)
        ax2.set_yticks(list(ypos))
        ax2.set_yticklabels(names, fontsize=9)
        ax2.invert_yaxis()
        ax2.set_xlabel("产出占比 (%)", fontsize=9)
        ax2.set_title("模型预测占比", fontsize=11, color="#142A43")
        for i, v in enumerate(vals):
            ax2.text(v + 0.4, i, f"{v:.1f}%", va="center", fontsize=8, color="#333")
        if observed:
            obs = [observed.get(k, 0.0) * 100 for k, _ in kinds]
            ax2.plot(obs, list(ypos), "o", color="#C0392B", label="观察值", markersize=5)
            ax2.legend(fontsize=8, loc="lower right")
        ax2.set_xlim(0, max(max(vals), 1) * 1.25)
        for s in ("top", "right"):
            ax2.spines[s].set_visible(False)

    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path
