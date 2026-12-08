#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性产出：校准 → 渲染当前布局 → 四个目标各优化一次 → 渲染 → 写报告

    python tools/make_report.py --pps 1e41 --budget 400 --runs 2
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wlayout import defs, model, optimizer, render, save  # noqa: E402
from wlayout.cli import OBSERVED, parse_obs, render_ascii  # noqa: E402
from wlayout import history as hist_mod                   # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out")


def fmt(v: float) -> str:
    return f"{v:.4g}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pps", type=float, default=None,
                    help="总 WpS；默认读存档最后一个采样")
    ap.add_argument("--obs", help='手动指定观察占比，如 "nut_cutter=.30,water=.22"')
    ap.add_argument("--no-pocket", action="store_true", help="不把 Warp Pocket 的组件算进候选")
    ap.add_argument("--init", default="paper", choices=["current", "order", "paper"])
    ap.add_argument("--ea", type=int, default=100)
    ap.add_argument("--packings", type=int, default=200)
    ap.add_argument("--iters", type=int, default=1600)
    ap.add_argument("--budget", type=int, default=400)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    board = save.load_board(include_pocket=not args.no_pocket)
    h = hist_mod.load()
    # 默认用最近一天日线（validate 实测比累计收入准：1.9pp vs 5.2pp）
    obs = h.shares("daily", 1) or h.shares("income") or dict(OBSERVED)
    if getattr(args, "obs", None):
        obs = parse_obs(args.obs)
    obs_source = ("命令行 --obs" if getattr(args, "obs", None)
                  else "存档 historyLongTerm 最近一天 avgWpsByWidget")
    auto_pps = h.latest_wps()
    if not args.pps and auto_pps > 0:
        args.pps = auto_pps
    p = model.calibrate(board, obs)
    from wlayout import optimizer as _opt
    board, parked = _opt.park_idle(board, p)
    if parked:
        print("收回零产出组件：", "、".join(defs.CN_NAME.get(x.kind, x.kind) for x in parked))
    sh0 = model.shares(model.solve(board, p))
    total0 = sum(model.channels(model.solve(board, p)).values())
    p.global_mult = args.pps / max(1e-30, total0)      # 把绝对量级对齐到你观察的 PPS
    det = model.solve(board, p)
    ch = model.channels(det)

    render.render_board(board, p, os.path.join(args.out, "current.png"),
                        title="当前布局（模型校准后）", observed=obs)

    lines = []
    lines.append("# Widget Idle 布局模拟与优化报告\n")
    lines.append(f"- 存档：`slot-1`，棋盘 {board.cols}×{board.rows}，"
                 f"放置 {len(board.placed())} 台（另有 {len(board.widgets) - len(board.placed())} 台在 Warp Pocket）")
    lines.append(f"- 教义：{ {k: v.get('level') for k, v in board.doctrine_levels.items()} }")
    lines.append(f"- 观察占比来源：**{obs_source}**；PPS 口径：**{args.pps:g}**（存档最近采样）")
    lines.append(f"- 模型总产出：**{fmt(sum(ch.values()))}**")
    lines.append(f"- 通道：idle={fmt(ch['idle'])}  click={fmt(ch['click'])}  "
                 f"typing={fmt(ch['typing'])}  obol={fmt(ch['obol'])}\n")

    lines.append("## 1. 占比拟合（kappa 校准）\n")
    lines.append("| 组件 | 观察 | 模型 | 误差 |")
    lines.append("|---|---:|---:|---:|")
    for k, want in sorted(obs.items(), key=lambda t: -t[1])[:10]:
        got = sh0.get(k, 0.0)
        lines.append(f"| {defs.CN_NAME.get(k, k)} | {want*100:.1f}% | {got*100:.1f}% | "
                     f"{abs(got-want)*100:.1f}pp |")
    rest = max(0.0, 1 - sum(obs.values()))
    got_rest = max(0.0, 1 - sum(sh0.get(k, 0.0) for k in obs))
    lines.append(f"| 其余 | {rest*100:.1f}% | {got_rest*100:.1f}% | {abs(got_rest-rest)*100:.1f}pp |")
    lines.append("\nkappa（按组的校准系数）：\n")
    lines.append("| 组件 | kappa |")
    lines.append("|---|---:|")
    for k, v in sorted(p.kappa.items(), key=lambda t: -t[1]):
        lines.append(f"| {defs.CN_NAME.get(k, k)} | {v:.4f} |")

    lines.append("\n![当前布局](current.png)\n")

    norm = optimizer.baseline_norm(board, p)
    base_scores = {}
    from wlayout import history as _hist
    _h = _hist.load()
    objectives = dict(optimizer.OBJECTIVES)
    pool = board.widgets if not args.no_pocket else board.placed()
    for obj, weights in objectives.items():
        p.kind_scale = {}
        if obj == "income":
            from wlayout import interaction as _it
            p.kind_scale = optimizer.income_weights(board, p, _h, _it)
        sc = optimizer.score_board(board, p, weights, norm)
        base_scores[obj] = sc.total
        total, best = optimizer.optimize_full(board, p, weights, norm,
                                              packings=args.packings,
                                              iters=args.iters, seeds=args.runs,
                                              init=args.init, ea=args.ea,
                                              widgets=pool)
        best_board = optimizer._board_with(board, best)
        img = os.path.join(args.out, f"best_{obj}.png")
        render.render_board(best_board, p, img,
                            title=f"{obj} 最优 · {fmt(total)}（+{(total/base_scores[obj]-1)*100:.1f}%）",
                            observed=obs)
        lines.append(f"\n## 2.{list(optimizer.OBJECTIVES).index(obj)+1} 目标 `{obj}`\n")
        lines.append(f"- 得分：{fmt(base_scores[obj])} → **{fmt(total)}**"
                     f"（{(total/base_scores[obj]-1)*100:+.1f}%）")
        d2 = model.solve(best_board, p)
        sh2 = model.shares(d2)
        lines.append(f"- 占比：{', '.join(f'{defs.CN_NAME.get(k,k)} {v*100:.0f}%' for k, v in sorted(sh2.items(), key=lambda t: -t[1])[:5])}")
        lines.append("\n```")
        lines.append(render_ascii(best_board))
        lines.append("```\n")
        before = {w.iid: (w.x, w.y) for w in board.placed()}
        moves = [(defs.CN_NAME.get(w.kind, w.kind), before[w.iid], (w.x, w.y))
                 for w in best if w.iid in before and before[w.iid] != (w.x, w.y)]
        if moves:
            lines.append("移动清单：\n")
            lines.append("| 组件 | 旧 | 新 |")
            lines.append("|---|---|---|")
            for name, o, n in moves:
                lines.append(f"| {name} | ({o[0]},{o[1]}) | ({n[0]},{n[1]}) |")
        lines.append(f"\n![{obj}](best_{obj}.png)\n")

    lines.append("\n## 3. 模型说明\n")
    lines.append("直接来自游戏源码（旧版 3.13.37，`ZJ` 定义表 / `_Cs` / `$O` / `Sg` / `qO` / `Gl`）："
                 "基础产出、等级线性、`Mark=100^(m-1)`、升级 `∏effectValue`、"
                 "教义 Workshop `(1+0.01L)×∏milestone`、相邻判定（含斜向）、加热 ×1.45。\n")
    lines.append("近似项：协同是事件式结算（`k_t`），静态建模用**每邻居等效权重** `COUPLING`；"
                 "手动点击/打字、幻境天气、灵膏等动态量吸收进按组的 `kappa`。\n")

    path = os.path.join(args.out, "report.md")
    io.open(path, "w", encoding="utf-8").write("\n".join(lines))
    print(f"报告已写入 {path}")
    print(f"图片在 {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
