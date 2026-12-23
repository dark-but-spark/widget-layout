#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""命令行入口

  python -m wlayout.cli sim
  python -m wlayout.cli calibrate --obs "nut_cutter=.29,water=.21,char_crusher=.12,clipboard=.11,clock=.09"
  python -m wlayout.cli render  --out out/board.png
  python -m wlayout.cli opt     --objective balanced --topk 5 --render out/best.png
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

from . import (__version__, active as active_mod, ascension as asc_mod, defs, history as hist_mod,
               interaction as it_mod,
               flags as flags_mod, model, newver, optimizer, participation as part_mod,
               render, save, segments as seg_mod,
               upgrades, usage as usage_mod, variants as var_mod, watch as watch_mod)


def _fmt(v: float) -> str:
    return f"{v:.4g}"


DEFAULT_KAPPA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "kappa.json")


def _load_kappa(path: str | None) -> dict:
    """默认读 data/kappa.json（已经用观察占比校准过）；--kappa 可覆盖"""
    p = path or DEFAULT_KAPPA
    if p and os.path.exists(p):
        with io.open(p, encoding="utf-8") as fh:
            return json.load(fh).get("kappa", {})
    return {}


def _observed(args) -> tuple[dict, str]:
    """观察占比来源：--obs 手动 > 存档历史（statsIncome.byWidget / 日线）> 内建默认"""
    if getattr(args, "obs", None):
        return parse_obs(args.obs), "命令行 --obs"
    if getattr(args, "no_obs_from_save", False):
        return dict(OBSERVED), "内建默认"
    try:
        h = hist_mod.load()
        src = getattr(args, "obs_source", "daily") or "daily"
        sh = h.shares("income" if src == "income" else "daily",
                      days=int(getattr(args, "obs_days", 1) or 1))
        if sh:
            return sh, f"存档 {src}"
    except Exception:
        pass
    return dict(OBSERVED), "内建默认"


def _pps(args) -> float:
    """总 WpS：--pps 优先；否则读存档最后一个采样（historyDaily.wps）"""
    if getattr(args, "pps", None):
        return float(args.pps)
    try:
        v = hist_mod.load().latest_wps()
        if v > 0:
            return v
    except Exception:
        pass
    return 1e41


def parse_weather_mix(spec: str | None) -> dict | None:
    """--weather-mix "breach=.3,unstable=.4,seeping=.3"；也接受单一状态 "incursion" """
    if not spec:
        return None
    out = {}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=")
            out[k.strip()] = float(v)
        else:
            out[part] = 1.0
    total = sum(out.values()) or 1.0
    return {k: v / total for k, v in out.items()}


def _params(args, board) -> model.Params:
    p = model.Params()
    # 存档里的能力开关
    try:
        st = save.load_state(getattr(args, "save", None))
        fl = flags_mod.derive(st)
        p.covenant_scale = fl.covenant_scale
        p.jewel_iid = fl.jewel_iid
        asc = asc_mod.derive(st)
        p.ascension_mult = asc.production_mult       # skilled_hands：×1.1/级
        p.warp_echo_mult = asc.warp_echo_mult        # warp_echo：+0.1/级
    except Exception:
        pass
    mix = parse_weather_mix(getattr(args, "weather_mix", None))
    if mix:
        p.weather_mix = mix
    else:
        try:
            measured = it_mod.measured_weather_mix(hist_mod.load(getattr(args, "save", None)))
            if measured:
                p.weather_mix = measured      # 存档里 sky:* 计数实测，比经验值可靠
        except Exception:
            pass
    p.kappa = _load_kappa(getattr(args, "kappa", None))
    obs, _src = _observed(args)
    if getattr(args, "calibrate", False) or getattr(args, "obs", None) or not args.kappa:
        if obs:
            # 默认：闭式归因（存档里就有占比，不必迭代拟合）
            # --fit 时才用旧的迭代 IPF
            for _ in range(3):     # 归因 / kappa 与相位间隔交替收敛
                if getattr(args, "ipf", False):
                    p = model.calibrate(board, obs, p)
                else:
                    p = model.attribute_kappa(board, obs, p)
                if obs.get("warp_augur", 0) > 0:
                    p.epoch_seconds = model.calibrate_epoch(board, p, obs["warp_augur"])
    # 把绝对量级对齐到存档里最近一次采样的 WpS
    target = _pps(args)
    base = sum(model.channels(model.solve(board, p)).values())
    if target > 0 and base > 0:
        p.global_mult = target / base
    return p


# 观察值：来自玩家在游戏内看到的产出占比（存档里没有这个数据，只能人工报数）
OBSERVED = {"nut_cutter": 0.29, "water": 0.21, "char_crusher": 0.12,
            "clipboard": 0.11, "clock": 0.09}


def parse_obs(spec: str | None) -> dict:
    """把 "nut_cutter=.30,water=.22" 解析成 {kind: 占比}；支持中文别名与百分数"""
    if not spec:
        return dict(OBSERVED)
    alias = {v: k for k, v in defs.CN_NAME.items()}
    out = {}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        k, v = part.split("=")
        k = k.strip()
        k = alias.get(k, k)
        val = float(v.strip().rstrip("%"))
        if val > 1.0:
            val /= 100.0
        out[k] = val
    return out


def cmd_sim(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    obs, obs_from = _observed(args)
    det = model.solve(board, p)
    ch = model.channels(det)
    sh = model.shares(det)
    print(f"棋盘 {board.cols}×{board.rows}，组件 {len(board.placed())} 台"
          f"（Pocket {sum(1 for w in board.widgets if w.pocket)} 台）")
    print(f"教义：{board.doctrine_levels}")
    print(f"观察占比来源：{obs_from}（{len(obs)} 个组件）；PPS 口径：{_pps(args):.4g}")
    if board.overlaps():
        print(f"!! 重叠 {len(board.overlaps())} 处")
    if board.out_of_bounds():
        print("!! 越界:", board.out_of_bounds())
    print(f"\n总产出 {_fmt(sum(ch.values()))}   "
          + "  ".join(f"{k}={_fmt(v)}" for k, v in ch.items()))
    _salve_ws = [x for x in board.placed() if x.kind == "warp_salve"]
    if _salve_ws:
        _tier = getattr(args, "salve_tier", "steeping") or "steeping"
        _lv = _salve_ws[0].level
        _amt = min(model.salve_capacity(_tier, _lv),
                   model.salve_sustainable_obols_per_hour(_tier))
        _tot = sum(ch.values()) or 1.0
        _acc = model.salve_hourly(_tier, _amt, _tot, 1.0, level=_lv)
        print(f"灵膏兑换（{_tier}，1 次/小时，每次 {_acc['obols_per_exchange']:.1f} obol，"
              f"可持续 {model.salve_sustainable_obols_per_hour(_tier):.1f}/小时）："
              f"消耗 {_acc['seconds_of_production']:.0f} 秒产出"
              f"（全盘的 {_acc['wps_drain'] / _tot * 100:.0f}%）")
    print(f"\n{'组件':<16}{'中文':<8}{'Lv':>4}{'Mk':>4}{'邻居':>5}{'静态':>11}"
          f"{'协同':>7}{'合计':>11}{'占比':>8}")
    pos = {w.iid: w for w in board.placed()}
    for d in sorted(det.values(), key=lambda x: -x.final):
        w = pos[d.iid]
        print(f"{d.kind:<16}{defs.CN_NAME.get(d.kind, ''):<8}{w.level:>4}{w.mark:>4}"
              f"{d.neighbors:>5}{_fmt(d.static):>11}{d.link:>7.2f}"
              f"{_fmt(d.final):>11}{sh.get(d.kind, 0) * 100:>7.1f}%"
              f"{(obs.get(d.kind, 0) * 100):>7.1f}%")
    if getattr(args, "precise", False):
        print("")
        print("== 全精度（科学计数法，repr 级别）==")
        for d in sorted(det.values(), key=lambda x: -x.final):
            print(f"  {d.kind:16} {d.final:.10e}")
        print(f"  {'TOTAL':16} {sum(ch.values()):.10e}")

    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(json.dumps({
            "channels": ch, "shares": sh,
            "details": [{"iid": d.iid, "kind": d.kind, "static": d.static,
                         "link": d.link, "heat": d.heat, "final": d.final,
                         "neighbors": d.neighbors} for d in det.values()],
        }, ensure_ascii=False, indent=1))
        print(f"\n已写入 {args.json}")
    return 0


def cmd_calibrate(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    if args.obs:
        obs = parse_obs(args.obs)
        src = "命令行 --obs"
    else:
        obs, src = _observed(args)
    print(f"观察占比来源：{src}，{len(obs)} 个组件")
    p = model.calibrate(board, obs)
    sh = model.shares(model.solve(board, p))
    print("校准 kappa（按组）:")
    for k, v in sorted(p.kappa.items(), key=lambda t: -t[1]):
        print(f"  {k:16} {v:.4f}")
    print("\n拟合 vs 观察:")
    for k, want in obs.items():
        got = sh.get(k, 0.0)
        print(f"  {defs.CN_NAME.get(k, k):6} 观察 {want * 100:5.1f}%  模型 {got * 100:5.1f}%"
              f"  误差 {abs(got - want) * 100:4.1f}pp")
    rest = 1 - sum(obs.values())
    got_rest = 1 - sum(sh.get(k, 0.0) for k in obs)
    print(f"  {'其余':6} 观察 {rest * 100:5.1f}%  模型 {got_rest * 100:5.1f}%")
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(json.dumps({"kappa": p.kappa,
                                                                     "observed": obs}, indent=1))
        print(f"\nkappa 已写入 {args.json}")
    return 0


def cmd_render(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    obs, _src = _observed(args)
    out = render.render_board(board, p, args.out, title=args.title or "当前布局",
                              observed=obs if (args.show_observed or True) else None,
                              sprites=not args.no_sprites, palette=args.palette,
                              sprite_inset=args.sprite_inset, fit=args.fit)
    print(f"已渲染 {out}")
    return 0


def cmd_opt(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    widgets = board.widgets if args.keep_pocket else board.placed()
    _apply_constraints(args)
    weights = optimizer.OBJECTIVES.get(args.objective, optimizer.DEFAULT_WEIGHTS)
    if args.objective == "income":
        ks = optimizer.income_weights(board, p, hist_mod.load(args.save), it_mod)
        p.kind_scale = ks
        weights = optimizer.OBJECTIVES["balanced"]
        top = sorted(ks.items(), key=lambda t: -t[1])[:5]
        print("收入权重（真实收入 ÷ 被动产出，中位数归一）："
              + "、".join(f"{defs.CN_NAME.get(k, k)}×{v:.1f}" for k, v in top))
    norm = optimizer.baseline_norm(board, p)
    base_sc = optimizer.score_board(board, p, weights, norm)
    hr = upgrades.headroom(board, p)
    print(f"布局理论天花板 ×{hr['ratio']:.2f}（超过这个数就只能靠升级了）")
    print(f"目标 {args.objective}  权重 {weights}")
    print(f"当前得分 {base_sc.total:.6g}   通道 "
          + "  ".join(f"{k}={_fmt(v)}" for k, v in base_sc.channels.items()))

    if getattr(args, "auto_pocket", False):
        t_ap, ws_ap, drops = optimizer.auto_pocket(board, p, weights, norm,
                                                   iters=max(120, args.iters // 3))
        if drops:
            print(f"棋盘放不下全部 {len(board.widgets)} 台（{sum(w.w * w.h for w in board.widgets)} 格 > 28），"
                  f"建议留 Pocket：" + "、".join(defs.CN_NAME.get(k, k) for k in drops))
            print(f"  这样最优得分 {t_ap:.4g}")
        elif ws_ap:
            print("全部组件都能放下，无需取舍")
    if args.park_idle:
        board, parked = optimizer.park_idle(board, p)
        if parked:
            names = "、".join(defs.CN_NAME.get(x.kind, x.kind) for x in parked)
            cells = sum(x.w * x.h for x in parked)
            print(f"已把零产出组件收回 Pocket：{names}（腾出 {cells} 格）")
            base_sc = optimizer.score_board(board, p, weights, norm)
    if args.packings > 0:
        total, placed = optimizer.optimize_full(board, p, weights, norm,
                                                packings=args.packings,
                                                iters=args.iters, seeds=args.runs,
                                                init=getattr(args, "init", "paper"),
                                                ea=getattr(args, "ea", 100),
                                                widgets=widgets,
                                                include_current=not args.cold)
    else:
        total, placed = optimizer.optimize(board, p, weights, norm,
                                           runs=args.runs, iters=args.iters,
                                           init=getattr(args, "init", "paper"),
                                           ea=getattr(args, "ea", 100),
                                           include_current=not args.cold)
    results = [(total, placed)]
    print(f"  {total:.6g}  ({(total / max(1e-9, base_sc.total) - 1) * 100:+.1f}%)")
    results.sort(key=lambda t: -t[0])

    seen, top = set(), []
    for total, placed in results:
        sig = optimizer.signature(placed)
        if sig in seen:
            continue
        seen.add(sig)
        top.append((total, placed))
        if len(top) >= args.topk:
            break

    best_total, best = top[0]
    best_board = optimizer._board_with(board, best)
    if best_board.overlaps() or best_board.out_of_bounds():
        raise SystemExit("内部错误：优化结果不合法")
    if len(best) != len(board.placed()):
        print(f"!! 注意：只放下 {len(best)}/{len(board.placed())} 台")
    print(f"\n最优 {best_total:.6g}  ({(best_total / max(1e-9, base_sc.total) - 1) * 100:+.1f}%)")
    before = {w.iid: (w.x, w.y) for w in board.placed()}
    for w in best:
        o = before.get(w.iid)
        if o and o != (w.x, w.y):
            print(f"  {defs.CN_NAME.get(w.kind, w.kind):8}({o[0]},{o[1]}) → ({w.x},{w.y})")
    print("\n推荐布局：")
    print(render_ascii(best_board))

    if args.render:
        render.render_board(best_board, p, args.render,
                            title=f"推荐布局 · {args.objective} · {best_total:.4g}",
                            observed=OBSERVED)
        print(f"\n已渲染 {args.render}")
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(json.dumps({
            "objective": args.objective, "score": best_total,
            "layout": [{"kind": w.kind, "x": w.x, "y": w.y, "w": w.w, "h": w.h} for w in best],
            "top": [{"score": t, "layout": [{"kind": w.kind, "x": w.x, "y": w.y}
                                            for w in pl]} for t, pl in top],
        }, ensure_ascii=False, indent=1))
        print(f"已写入 {args.json}")
    return 0


def _constraints(args) -> object:
    """解析 --must-include / --must-adjacent / --forbid / --prefer"""
    inc = {x.strip() for x in (getattr(args, "must_include", "") or "").split(",") if x.strip()}
    forb = {x.strip() for x in (getattr(args, "forbid", "") or "").split(",") if x.strip()}
    adj = []
    for pair in (getattr(args, "must_adjacent", "") or "").split(";"):
        pair = pair.strip()
        if ":" in pair:
            a, b = pair.split(":", 1)
            adj.append((a.strip(), b.strip()))
    prefer = {}
    for kv in (getattr(args, "prefer", "") or "").split(","):
        kv = kv.strip()
        if ":" in kv:
            k, v = kv.split(":", 1)
            try:
                prefer[k.strip()] = float(v)
            except ValueError:
                pass
    return optimizer.Constraints(must_include=inc, forbid=forb,
                                 must_adjacent=adj, prefer=prefer)


def _apply_constraints(args) -> None:
    c = _constraints(args)
    optimizer.set_constraints(None if c.empty() else c)
    if not c.empty():
        print(f"约束：必须上盘={sorted(c.must_include) or '-'} 必须相邻={c.must_adjacent or '-'} "
              f"禁止={sorted(c.forbid) or '-'} 偏好={c.prefer or '-'}")


def _inputs(args) -> it_mod.Inputs:
    inp = it_mod.Inputs()
    try:
        fl = flags_mod.derive(save.load_state(getattr(args, "save", None)))
        if not fl.global_input:
            # 全局输入关掉：点击/打字只在窗口内生效，按半量估
            inp.clicks_per_hour *= 0.5
            inp.keys_per_hour *= 0.5
        if fl.auto_cursor:
            # 自动光标会自己点，后台点击率至少有这个地板值
            inp.clicks_per_hour = max(inp.clicks_per_hour, 300.0)
    except Exception:
        pass
    for name in ("clicks_per_hour", "keys_per_hour", "slide_px_per_ms",
                 "slide_seconds_per_hour", "spins_per_hour", "jumps_per_hour"):
        v = getattr(args, name, None)
        if v is not None:
            setattr(inp, name, float(v))
    try:
        rate = it_mod.measured_catch_rate(hist_mod.load(getattr(args, "save", None)))
        if rate > 0:
            inp.obol_catch_ratio = rate
    except Exception:
        pass
    return inp


def cmd_watch(args) -> int:
    """看 tools/watch.py 采到的真实操作频率"""
    r = watch_mod.rates(args.log, args.window)
    rows = watch_mod.load_rows(args.log)
    if not r:
        print(f"{args.log} 还没有数据。先跑采样器：")
        print(f"  python tools/watch.py --interval 20")
        return 1
    print(f"采样 {len(rows)} 条（窗口 {args.window}）；日志 {args.log}")
    print("")
    print(f"{'计数器':32}{'次/小时':>12}")
    hot = sorted(((k, v) for k, v in r.items() if v > 0), key=lambda t: -t[1])
    for k, v in hot[:args.top]:
        print(f"{k:32}{v:>12.1f}")
    if not hot:
        print("  （窗口内没有事件；多采一会儿）")
    inp = watch_mod.to_inputs(r, _inputs(args))
    print("")
    print("映射到输入速度：")
    print(f"  冲压点击 {inp.clicks_per_hour:.0f}/h   粉碎机 {inp.keys_per_hour:.0f} 键/h   "
          f"恐龙 {inp.jumps_per_hour:.0f} 跳/h   老虎机 {inp.spins_per_hour:.0f} 转/h   "
          f"拾取率 {inp.obol_catch_ratio:.0%}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"rates": r, "inputs": inp.__dict__, "samples": len(rows)},
            ensure_ascii=False, indent=1))
        print("已写入 " + args.json)
    return 0


def cmd_participation(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    h = hist_mod.load(args.save)
    inp = _inputs(args)
    part = part_mod.Participation(intensity=args.intensity)
    rows = part_mod.breakdown(board, p, h, inp, part)
    passive = sum(model.channels(model.solve(board, p)).values())
    active = sum(r["value_per_hour"] for r in rows)

    print(f"参与强度 = {args.intensity:.2f}（1.0 = 存档里的日常强度）")
    print(f"被动产出 {passive:.4g}/小时；参与相关 {active:.4g}/小时；合计 {passive + active:.4g}")
    print("")
    print("== 机制清单（★=必须主动，○=后台可触发，·=纯挂机）==")
    print(f"{'':2}{'机制':16}{'组件':14}{'单位':6}{'强度后频率':>12}{'每次收益':>12}{'产出/小时':>14}")
    mark = {"active": "★", "semi": "◐", "background": "○", "idle": "·"}
    for r in rows:
        if r["base_rate"] <= 0 and r["value_per_hour"] <= 0:
            continue
        print(f"{mark[r['trigger']]:2}{r['cn']:16}{defs.CN_NAME.get(r['widget'], r['widget']):14}"
              f"{'':6}{r['rate']:>12.3g}{r['per_event']:>12.4g}{r['value_per_hour']:>14.4g}")
    print("")
    print("== 参与强度 → 总收入 ==")
    print(f"{'强度':>6}{'被动':>14}{'参与':>14}{'合计':>14}")
    for row in part_mod.intensity_curve(board, p, h, inp):
        print(f"{row['intensity']:>6.1f}{row['passive']:>14.4g}{row['active']:>14.4g}"
              f"{row['total']:>14.4g}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"intensity": args.intensity, "passive": passive, "rows": rows,
             "curve": part_mod.intensity_curve(board, p, h, inp),
             "catalog": part_mod.catalog()}, ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_variants(args) -> int:
    """幻境/教义变体：哪些能开、互相排斥的组合、每种组合下的最优布局"""
    st = save.load_state(args.save)
    rows = var_mod.describe(st)
    cur = var_mod.current(st)
    print("当前选择：" + "、".join(f"{g}={v}" for g, v in cur.items()))
    print("")
    print(f"{'组':12}{'变体':22}{'选中':>5}  效果")
    for r in rows:
        print(f"{r['group']:12}{r['cn']:22}{'✓' if r['enabled'] else '':>5}  {r['effect']}")
    combos = var_mod.combinations(st)
    print("")
    print(f"互斥组合 {len(combos)} 种：" + "；".join(
        "/".join(f"{k}={v}" for k, v in c.items()) for c in combos[:4]))
    if not args.compare:
        return 0

    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    print("")
    print("== 每种组合下的最优布局（同一套搜索预算）==")
    print(f"{'组合':44}{'得分':>12}{'相对当前':>10}")
    best = None
    for combo in combos:
        p = _params(args, board)
        var_mod.apply_choice(p, combo, st)
        weights = optimizer.OBJECTIVES[args.objective]
        norm = optimizer.baseline_norm(board, p)
        total, ws = optimizer.optimize_full(board, p, weights, norm,
                                            packings=args.packings,
                                            iters=args.iters, seeds=1)
        same = all(combo.get(k) == v for k, v in cur.items())
        tag = " ←当前" if same else ""
        print(f"{str(combo):44}{total:>12.5g}{'':>10}{tag}")
        if best is None or total > best[0]:
            best = (total, combo, ws)
    if best:
        print("")
        print(f"最优组合：{best[1]}  得分 {best[0]:.5g}")
    return 0


def cmd_ascension(args) -> int:
    """转生永久加成（salvage）：哪些影响产出、哪些只是券/槽位"""
    st = save.load_state(args.save)
    a = asc_mod.derive(st)
    print(f"产出倍率 skilled_hands ×{a.production_mult:.3f}  "
          f"Warp Echo ×{a.warp_echo_mult:.2f}  出行 obol={a.trip_obol_share}")
    print("")
    print(f"{'salvage':18}{'等级':>5}{'接入':>5}  效果")
    for r in asc_mod.describe(st):
        print(f"{r['key']:18}{r['level']:>5}{'Y' if r['wired'] else '-':>5}  {r['effect']}")
    bp = asc_mod.blueprints(st)
    print("")
    print("转生解锁的组件升级（改变产出手段，不是乘数）：")
    if bp:
        for kind, specs in bp.items():
            print(f"  {defs.CN_NAME.get(kind, kind):10}{', '.join(specs)}")
    else:
        print("  （无）")
    all_bp = {k: v for k, v in asc_mod.nodes().items() if v.get("widgetId")}
    locked = [k for k in all_bp if asc_mod.derive(st).level(k) <= 0]
    if locked:
        print(f"  未解锁 {len(locked)} 个：" + "、".join(locked[:8]) + ("…" if len(locked) > 8 else ""))
    return 0


def cmd_flags(args) -> int:
    """存档里的能力开关，以及它们有没有被模型接进去"""
    st = save.load_state(args.save)
    f = flags_mod.derive(st)
    print(f"Attunement {f.attunement_level} → covenantScale **{f.covenant_scale:.2f}**"
          f"（占候仪爆发/复印都乘它）")
    print(f"宝石挂在 {f.jewel_iid or '（无）'}；全局输入 {'开' if f.global_input else '关'}；"
          f"自动光标 {'有' if f.auto_cursor else '无'}"
          + (f"（累计 {f.auto_cursor_hours:.0f}h）" if f.auto_cursor else ""))
    print("")
    print(f"{'开关':34}{'值':>8}{'已接入':>7}  影响")
    for r in flags_mod.describe(f):
        v = r["value"]
        vs = f"{v:g}" if isinstance(v, (int, float)) else str(v)[:8]
        print(f"{r['flag']:34}{vs:>8}{'✓' if r['wired'] else '—':>7}  {r['effect']}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"covenant_scale": f.covenant_scale, "jewel": f.jewel_iid,
             "global_input": f.global_input, "auto_cursor": f.auto_cursor,
             "globals": sorted(f.globals), "salvage": f.salvage}, ensure_ascii=False, indent=1))
        print("已写入 " + args.json)
    return 0


def cmd_expect(args) -> int:
    """不改摆法：只看当前放置，自动解析各机制会以什么频率触发"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    h = hist_mod.load(args.save)
    inp = _inputs(args)
    wr = watch_mod.rates(args.log, args.window) if os.path.exists(args.log) else {}

    rows = part_mod.expected_table(board, p, h, inp, wr,
                                   intensities=(0.5, 1.0, 2.0))
    summ = part_mod.trigger_summary(rows, args.intensity)
    print(f"当前放置 {len(board.placed())} 台；参与强度 {args.intensity:g}；"
          f"采样数据 {'有' if wr else '无（建议跑 tools/watch.py）'}")
    print("")
    print(f"{'':2}{'机制':16}{'类型':10}{'历史频率':>12}{'采样频率':>12}"
          f"{'期望@0.5':>11}{'@1':>11}{'@2':>11}")
    mark = {"active": "★", "semi": "◐", "background": "○", "idle": "·"}
    for r in rows[:args.top]:
        sampled = f"{r['rate_sampled']:.1f}" if r["rate_sampled"] else "—"
        print(f"{mark[r['trigger']]:2}{r['cn']:16}{r['trigger_cn']:10}"
              f"{r['rate_hist']:>12.1f}{sampled:>12}"
              f"{r['rate@0.5']:>11.1f}{r['rate@1']:>11.1f}{r['rate@2']:>11.1f}")
    print("")
    print(f"按类型汇总（强度 {args.intensity:g}，次/小时）：")
    for k in ("active", "semi", "background", "idle"):
        if summ.get(k):
            print(f"  {part_mod.TRIGGER_CN[k]:8}{summ[k]:>12.1f}")
    print(f"  {'合计':8}{summ.get('total', 0):>12.1f}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"rows": rows, "summary": summ, "intensity": args.intensity},
            ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_localcheck(args) -> int:
    """当前布局是不是局部最优：枚举所有单步合法移动，看有没有能立刻改进的"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    weights = optimizer.OBJECTIVES.get(args.objective, optimizer.DEFAULT_WEIGHTS)
    norm = optimizer.baseline_norm(board, p)
    cur = optimizer.score_board(board, p, weights, norm).total

    widgets = board.placed()
    moves = optimizer.legal_moves(board, widgets)
    improving = []
    for mv in moves:
        tb = optimizer._board_with(board, mv)
        if not optimizer.is_legal(tb):
            continue
        sc = optimizer.score_board(tb, p, weights, norm).total
        if sc > cur + 1e-12:
            # 按 iid 比较：交换后同一 index 的格子不变，但"谁在这个格"变了
            before = {w.iid: w for w in widgets}
            moved = []
            for c in mv:
                a = before.get(c.iid)
                if a is not None and (a.x, a.y) != (c.x, c.y):
                    moved.append((a, c))
            improving.append((sc, moved))
    improving.sort(key=lambda t: -t[0])

    print(f"当前得分 {cur:.6g}；枚举 {len(moves)} 个单步合法移动")
    if not improving:
        print("→ **是局部最优**：没有任何单步能改进（至少在当前模型口径下）")
    else:
        print(f"→ 不是局部最优：有 {len(improving)} 个单步能改进，最好 +{(improving[0][0] / cur - 1) * 100:.1f}%")
        for sc, moved in improving[:args.top]:
            desc = "、".join(f"{defs.CN_NAME.get(a.kind, a.kind)}({a.x},{a.y})→({c.x},{c.y})"
                            for a, c in moved)
            print(f"   +{(sc / cur - 1) * 100:5.1f}%  {desc}")

    # 多起点对照（冷启动），看跳出局部最优能到哪
    if args.cold_runs > 0:
        best = cur
        for k in range(args.cold_runs):
            t, ws = optimizer.optimize(board, p, weights, norm, runs=1,
                                       iters=max(150, args.iters),
                                       init="paper", include_current=False)
            best = max(best, t)
        print("")
        print(f"冷启动 {args.cold_runs} 次最好 {best:.6g}"
              f"（{(best / cur - 1) * 100:+.1f}%）→ 局部最优的上限参考")
    return 0


def cmd_usage(args) -> int:
    """使用习惯：时长 / 24h 分布 / 每台组件的停留与特色统计 / 1h-6h-24h 窗口"""
    st = save.load_state(args.save)
    h = hist_mod.load(args.save)

    win = usage_mod.windows(h)
    print("== 窗口 PPS（historyDaily 是最近 24h 的滚动缓冲）==")
    if win:
        print(f"{'窗口':>5}{'采样':>6}{'均值 WpS':>13}{'峰值':>13}{'区间产出':>14}{'主动占比':>9}")
        for k in ("1h", "6h", "24h"):
            w = win.get(k)
            if not w:
                continue
            print(f"{k:>5}{w['samples']:>6}{w['wps_avg']:>13.3g}{w['wps_peak']:>13.3g}"
                  f"{w['produced']:>14.3g}{w['active_share'] * 100:>8.1f}%")
    else:
        print("  （没有采样）")

    play = usage_mod.hourly_playtime(st)
    if play["by_hour"]:
        print("")
        print(f"== 游玩时段分布（累计 {play['total_hours']:.1f}h，最长会话 {play['longest_session_h']:.1f}h）==")
        peak = play["peak_hour"]
        for hh in range(24):
            v = play["by_hour"].get(hh, 0.0)
            bar = "█" * int(round(v / max(1e-9, max(play["by_hour"].values())) * 24))
            mark = " ←峰值" if hh == peak else ""
            print(f"  {hh:02d}h {v:6.2f}h {bar}{mark}")

    life = usage_mod.lifetime(st)
    if life["playtime_h"] > 0:
        print("")
        print("== 生涯总量 ==")
        print(f"  游玩时长 {life['playtime_h']:.1f}h   累计产出 {life['produced']:.4g}   峰值 WpS {life['peak_wps']:.4g}")
        print(f"  光标移动 {life['cursor_sweep_px'] / 1e6:.1f}M px（{life['cursor_per_hour'] / 1e3:.0f}k px/h）")
        print(f"  冲压点击 {life['cutter_clicks']:.0f}（{life['clicks_per_hour']:.0f}/h）  "
              f"板材 {life['plates_cut']:.0f}  字符 {life['chars_crushed']:.0f}")
        print(f"  Chamber 前台 {life['chamber_play_ms'] / 3.6e6:.2f}h / 后台 {life['chamber_background_ms'] / 3.6e6:.2f}h")

    print("")
    print("== 操作习惯（按组件，来自 statsWidgetStats）==")
    for grp in usage_mod.habits(st, lifetime=args.lifetime):
        parts = "、".join(f"{r['label']} {r['value']:.6g}" for r in grp["counters"])
        print(f"  {defs.CN_NAME.get(grp['widget'], grp['widget']):10}{parts}")
    life_h = usage_mod.lifetime(st)["playtime_h"] or 1.0
    cop = usage_mod.copier_frequency(st, life_h)
    print(f"  复印机合并频率：页 {cop['pages']:.0f} + 任务 {cop['jobs']:.0f} + 传真 {cop['faxes']:.0f}"
          f" = {cop['events']:.0f} 次（{cop['per_hour']:.1f}/小时）")

    los = usage_mod.loadouts(st)
    if los:
        print("")
        print("== 存档里的布局预设（boardLoadouts）==")
        for r in los:
            print(f"  槽位{r['index'] + 1} {r['name']}: {r['widgets']} 台组件")

    daily = usage_mod.daily_playtime(h)
    if daily:
        print("")
        print("== 逐日时长 ==")
        print(f"{'日期':12}{'时长(h)':>9}{'均值 WpS':>13}{'峰值':>13}")
        for d in daily[-args.days:]:
            print(f"{d['date']:12}{d['hours']:>9.2f}{d['avg_wps']:>13.3g}{d['peak_wps']:>13.3g}")

    tenure = usage_mod.slot_tenure(st)
    if tenure:
        print("")
        print("== 组件停留时长（statsSlotTenure：换位习惯）==")
        print(f"{'组件':14}{'当前格':>7}{'本格(h)':>9}{'总(h)':>8}{'换过几格':>9}  最常待的格子")
        for r in tenure[:args.top]:
            cells = "、".join(f"{c}:{v:.1f}h" for c, v in r["top_cells"])
            print(f"{defs.CN_NAME.get(r['kind'], r['kind']):14}{str(r['cell']):>7}"
                  f"{r['hours_current']:>9.1f}{r['hours_total']:>8.1f}{r['moves']:>9}  {cells}")

    share = usage_mod.window_usage_share(args.log, args.window)
    print("")
    if share:
        print("== 最近采样窗口的事件份额（tools/watch.py）==")
        for k, v in list(share.items())[:args.top]:
            print(f"  {defs.CN_NAME.get(k, k):12}{v * 100:>6.1f}%")
    else:
        print("== 最近窗口事件份额：还没有采样数据 ==")
        print("   先跑：python tools/watch.py --interval 20")

    rows = usage_mod.widget_counters(st, lifetime=args.lifetime)
    if rows:
        print("")
        print("== 组件特色统计（" + ("生涯" if args.lifetime else "当前档") + "）==")
        for r in rows[:args.top]:
            cs = "、".join(f"{k} {v:.0f}" for k, v in r["counters"].items())
            print(f"  {defs.CN_NAME.get(r['kind'], r['kind']):12}{cs[:110]}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"windows": win, "playtime": play, "daily": daily, "tenure": tenure,
             "window_share": share, "counters": rows}, ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_whereis(args) -> int:
    """自动识别的存档位置 + 候选列表"""
    root = save.save_root(verbose=True)
    print(f"使用中的存档目录：{root or '（未找到）'}")
    if root and os.path.isdir(root):
        files = [f for f in os.listdir(root) if f.endswith(".json")]
        files.sort(key=lambda f: -os.path.getmtime(os.path.join(root, f)))
        print(f"  {len(files)} 个文件，最新：")
        for f in files[:args.top]:
            p = os.path.join(root, f)
            print(f"    {time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(p)))}"
                  f"  {os.path.getsize(p) / 1024:8.1f} KB  {f[:48]}")
    else:
        print(f"  没找到；没装游戏时会回落到示例存档 data/sample_save.json")
    print("")
    print("候选目录（按优先级）：")
    for d in save._candidate_dirs()[:12]:
        mark = "✓" if d == root else " "
        print(f"  {mark} {d}")
    print("")
    print("覆盖方式：环境变量 WIDGET_IDLE_SAVE_DIR=<目录>，或 CLI 的 --save <文件>")
    return 0


def cmd_inspect(args) -> int:
    """存档里还有什么能解析：逐字段盘点 + 摘要"""
    import json as _json
    st = save.load_state(args.save)
    rows = []
    for k, v in st.items():
        try:
            size = len(_json.dumps(v))
        except Exception:
            size = 0
        rows.append((size, k, type(v).__name__, len(v) if hasattr(v, "__len__") else ""))
    rows.sort(reverse=True)
    print(f"存档 {len(st)} 个顶层字段（按体积排序）：")
    print(f"{'字段':28}{'类型':8}{'条目':>8}{'大小':>12}")
    for size, k, t, n in rows[:args.top]:
        print(f"{k:28}{t:8}{str(n):>8}{size / 1024:>10.1f}KB")
    print("")
    print("摘要：")
    def pick(path_keys, label):
        cur = st
        for kk in path_keys:
            if not isinstance(cur, dict):
                return
            cur = cur.get(kk)
        if cur is None:
            return
        if isinstance(cur, dict):
            print(f"  {label:18} {len(cur)} 项 → {', '.join(list(cur)[:6])}")
        elif isinstance(cur, list):
            print(f"  {label:18} {len(cur)} 条")
        else:
            print(f"  {label:18} {cur}")
    pick(["achievements", "unlocked"], "成就已解锁")
    pick(["achievements", "progress"], "成就进度")
    pick(["notes"], "笔记")
    pick(["coupons"], "票券")
    pick(["seenShopItems"], "商店已见")
    pick(["worksTutorial"], "教程")
    pick(["verbLog"], "操作日志")
    pick(["manualDiscoveries"], "手册发现")
    pick(["statsSlotTenure"], "槽位时长")
    pick(["statsSpending"], "消费统计")
    pick(["songWear"], "唱片磨损")
    pick(["ascension"], "转生状态")
    pick(["warpSeed"], "幻境种子")
    print("")
    # customData：组件上的自定义字段（隐藏机制常藏这里）
    print("组件 customData / specialUpgrades：")
    for w in (st.get("placedWidgets") or []):
        cd = w.get("customData") or {}
        if cd or w.get("specialUpgrades"):
            print(f"  {w.get('widgetId'):16} specials={len(w.get('specialUpgrades') or [])}  "
                  f"customData={list(cd)[:6]}")
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"keys": [{"key": k, "type": t, "len": n, "bytes": size}
                      for size, k, t, n in rows]}, ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_segments(args) -> int:
    """把历史按跳变分段，分段看 PPS 构成"""
    h = hist_mod.load(args.save)
    series = seg_mod.from_long_term(h.long_term) if args.source == "daily" else h.daily
    label = "日线" if args.source == "daily" else "采样"
    segs = seg_mod.segment(series, h.long_term, jump_decades=args.jump)
    if not segs:
        raise SystemExit("存档里没有可用的历史数据")
    print(f"{label} {len(series)} 条，按 |Δlog10(WpS)| ≥ {args.jump:g} 切成 {len(segs)} 段")
    print("")
    print(f"{'段':>3}{'时长(h)':>9}{'采样':>6}{'起 WpS':>11}{'止 WpS':>11}{'均值':>11}{'峰值':>11}{'倍数':>9}{'主动占比':>9}")
    for s in segs:
        print(f"{s.index:>3}{s.hours:>9.1f}{s.samples:>6}{s.wps_start:>11.3g}{s.wps_end:>11.3g}"
              f"{s.wps_avg:>11.3g}{s.wps_peak:>11.3g}{s.growth:>9.2f}{s.active_share * 100:>8.1f}%")
    print("")
    for s in segs:
        if args.top <= 0:
            break
        if not s.shares:
            continue
        print(f"段 {s.index}（{s.dates[0]} ~ {s.dates[-1]}）PPS 构成：")
        for k, v in sorted(s.shares.items(), key=lambda t: -t[1])[:args.top]:
            print(f"   {defs.CN_NAME.get(k, k):10}{v * 100:>6.1f}%")
        print("")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            seg_mod.to_dict(segs), ensure_ascii=False, indent=1))
        print("已写入 " + args.json)
    return 0


def cmd_validate(args) -> int:
    """拿存档里每天的分项产出验证模型（占比口径，因为只有当前的棋盘）"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    h = hist_mod.load(args.save)
    det = model.solve(board, p)
    pred = model.shares(det)

    days = h.long_term[-args.days:]
    if not days:
        raise SystemExit("存档里没有日线数据")
    kinds = sorted({k for d in days for k, v in d.by_widget.items() if v > 0})
    print(f"用 {len(days)} 天日线的 avgWpsByWidget 对比模型预测占比（{len(kinds)} 种组件）")
    print("")
    head = f"{'组件':14}{'模型':>8}" + "".join(f"{d.date[-5:]:>8}" for d in days)
    print(head)
    errs = []
    for k in sorted(kinds, key=lambda x: -pred.get(x, 0))[:12]:
        row = f"{defs.CN_NAME.get(k, k):14}{pred.get(k, 0) * 100:>7.1f}%"
        for d in days:
            tot = sum(v for v in d.by_widget.values() if v > 0) or 1.0
            row += f"{(d.by_widget.get(k, 0) / tot) * 100:>7.1f}%"
        print(row)
    def spearman(a: list[float], b: list[float]) -> float:
        n = len(a)
        if n < 3:
            return float("nan")
        ra = {v: i for i, v in enumerate(sorted(a))}
        rb = {v: i for i, v in enumerate(sorted(b))}
        d2 = sum((ra[x] - rb[y]) ** 2 for x, y in zip(a, b))
        return 1 - 6 * d2 / (n * (n * n - 1))

    for d in days:
        tot = sum(v for v in d.by_widget.values() if v > 0) or 1.0
        pairs = [(pred.get(k, 0.0), d.by_widget.get(k, 0) / tot) for k in kinds]
        mae = sum(abs(pv - mv) for pv, mv in pairs) / max(1, len(pairs))
        rho = spearman([a for a, _ in pairs], [b for _, b in pairs])
        errs.append((d.date, mae, rho))
    print("")
    print("每天的拟合质量（MAE=逐组件平均绝对误差；ρ=排序一致性）")
    print(f"  {'日期':12}{'MAE':>10}{'Spearman':>10}")
    for date, mae, rho in errs:
        print(f"  {date:12}{mae * 100:>9.1f}pp{rho:>10.3f}")
    best = min(errs, key=lambda t: t[1])
    print("")
    print(f"最接近的一天：{best[0]}（{best[1] * 100:.1f}pp）—— 通常就是当前布局成型之后")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"model_shares": pred,
             "days": [{"date": d.date, "shares": {k: v / (sum(x for x in d.by_widget.values() if x > 0) or 1)
                                                 for k, v in d.by_widget.items()}} for d in days],
             "mae": [{"date": a, "mae": b, "spearman": c} for a, b, c in errs]},
            ensure_ascii=False, indent=1))
        print("已写入 " + args.json)
    return 0


def cmd_strategy(args) -> int:
    """跑一个完整的最优策略：布局 + 变体 + 升级 + 转生 + Pocket + 灵膏 + 玩法"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    st = save.load_state(args.save)
    p = _params(args, board)
    h = hist_mod.load(args.save)
    inp = _inputs(args)

    print("=" * 74)
    print("最优策略（模型口径，全部来自当前存档）")
    print("=" * 74)

    # ---------- 1. 变体：synergy vs flow ----------
    cur_var = var_mod.current(st)
    base_p = model.Params(**{**p.__dict__})
    norm0 = optimizer.baseline_norm(board, p)
    scores = {}
    for combo in var_mod.combinations(st):
        q = model.Params(**{**p.__dict__})
        var_mod.apply_choice(q, combo, st)
        nrm = optimizer.baseline_norm(board, q)
        sc = optimizer.score_board(board, q, optimizer.OBJECTIVES["balanced"], nrm).total
        scores[tuple(sorted(combo.items()))] = sc
    best_var = max(scores, key=scores.get)
    print(f"1) 变体：当前 {cur_var}  得分 {scores[tuple(sorted(cur_var.items()))]:.4g}")
    print(f"   最优 {'/'.join(f'{k}={v}' for k, v in best_var)}  得分 {scores[best_var]:.4g}")

    # ---------- 2. 布局 ----------
    weights = optimizer.OBJECTIVES[args.objective]
    if args.objective == "income":
        p.kind_scale = optimizer.income_weights(board, p, h, it_mod)
    norm = optimizer.baseline_norm(board, p)
    base = optimizer.score_board(board, p, weights, norm).total
    total, placed = optimizer.optimize_full(board, p, weights, norm,
                                            packings=args.packings, iters=args.iters,
                                            seeds=max(1, args.runs), init="paper")
    print("")
    print(f"2) 布局（目标 {args.objective}）：{base:.4g} → {total:.4g}"
          f"（{(total / max(1e-9, base) - 1) * 100:+.1f}%）")
    before = {w.iid: (w.x, w.y) for w in board.placed()}
    moves = [(w.kind, before[w.iid], (w.x, w.y)) for w in placed
             if w.iid in before and before[w.iid] != (w.x, w.y)]
    for kind, o, n in moves:
        print(f"     {defs.CN_NAME.get(kind, kind):8}({o[0]},{o[1]}) → ({n[0]},{n[1]})")
    if not moves:
        print("     （当前布局已是这个目标下的局部最优）")

    # ---------- 3. 升级 ----------
    printed = sum(model.channels(model.solve(board, p)).values())
    opts = [o for o in upgrades.options(board, p) if o.delta > 0]
    payable = sorted([o for o in opts if o.cost == o.cost and o.cost > 0],
                     key=lambda o: -(o.delta / o.cost))
    marks = sorted([o for o in opts if o.action == "mark+1"], key=lambda o: -o.delta)[:3]
    print("")
    print("3) 升级顺序（每单位 widgets 增量）")
    for o in payable[:4]:
        print(f"     {defs.CN_NAME.get(o.kind, o.kind):8}{o.action:14}"
              f"成本 {o.cost:>12,.0f}  收益 {o.delta / printed * 100:>6.2f}%")
    if marks:
        print("     Mark+1（不花 widgets）："
              + "、".join(f"{defs.CN_NAME.get(o.kind, o.kind)} +{o.delta / printed * 100:.0f}%"
                         for o in marks))

    # ---------- 4. 转生 ----------
    bpr = [r for r in upgrades.blueprint_roi(board, p) if r["delta"] > 0]
    asc = asc_mod.derive(st)
    print("")
    print(f"4) 转生：skilled_hands ×{asc.production_mult:.2f}、warp_echo ×{asc.warp_echo_mult:.2f}、"
          f"出行 obol={asc.trip_obol_share}")
    if bpr:
        print("     下一个蓝图目标：" + "、".join(f"{r['salvage']}(+{r['delta_pct']:.1f}%)"
                                                 for r in bpr[:3]))
    else:
        print("     未解锁蓝图在当前盘上没有可算收益（多为机制型）")

    # ---------- 5. Pocket 取舍 ----------
    area = sum(w.w * w.h for w in board.widgets)
    if area > board.rows * board.cols:
        t_ap, _ws, drops = optimizer.auto_pocket(board, p, weights, norm,
                                                 iters=max(80, args.iters // 4))
        names = "、".join(defs.CN_NAME.get(k, k) for k in drops) or "—"
        print("")
        print(f"5) Pocket：{len(board.widgets)} 台需 {area} 格 > {board.rows * board.cols} 格"
              f" → 建议留 Pocket：{names}（其余上盘得分 {t_ap:.4g}）")

    # ---------- 6. 灵膏 ----------
    salve = [w for w in board.placed() if w.kind == "warp_salve"]
    if salve:
        lv = salve[0].level
        tier = args.salve_tier
        amt = min(model.salve_capacity(tier, lv), model.salve_sustainable_obols_per_hour(tier))
        acc = model.salve_hourly(tier, amt, printed or 1.0, 1.0, level=lv)
        print("")
        print(f"6) 灵膏：{tier} 档、每小时换 {acc['obols_per_hour']:.1f} obol，"
              f"消耗 {acc['seconds_of_production']:.0f} 秒产出")

    # ---------- 7. 玩法强度 ----------
    rows = part_mod.breakdown(board, p, h, inp)
    curve = part_mod.intensity_curve(board, p, h, inp, levels=(0.0, 0.5, 1.0, 1.5, 2.0))
    print("")
    print("7) 参与强度 → 总收入")
    for r in curve:
        print(f"     @{r['intensity']:.1f}  被动 {r['passive']:.3g} + 参与 {r['active']:.3g}"
              f" = {r['total']:.3g}")
    acts = active_mod.actions(board, p, inp, it_mod.measured_units(h, lifetime=False), h)
    res = active_mod.allocate(acts, active_mod.Willingness(minutes_per_hour=args.minutes))
    print(f"     主动玩法 {args.minutes:.0f} 分钟预算 → "
          + "、".join(f"{c['cn']}×{c['count']}" for c in res["chosen"][:4]))
    print("")
    print("=" * 74)
    print(f"预计总提升：布局 {(total / max(1e-9, base) - 1) * 100:+.1f}%"
          f" + 升级（见上）+ 转生；拥挤度 {area}/{board.rows * board.cols} 格")
    return 0


def cmd_advice(args) -> int:
    """一眼看完：收入权重、布局建议、升级 ROI、灵膏账、主动意愿"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    h = hist_mod.load(args.save)
    inp = _inputs(args)

    _apply_constraints(args)
    ks = optimizer.income_weights(board, p, h, it_mod)
    p.kind_scale = ks
    weights = optimizer.OBJECTIVES["balanced"]
    norm = optimizer.baseline_norm(board, p)
    base = optimizer.score_board(board, p, weights, norm)
    printed = sum(model.channels(model.solve(board, p)).values())

    print("=" * 72)
    print("收入总览")
    print("=" * 72)
    print(f"当前全盘（被动口径）{printed:.4g}；存档 PPS {_pps(args):.4g}")
    top = sorted(ks.items(), key=lambda t: -t[1])[:5]
    print("实测收入权重（真实收入 ÷ 被动产出）："
          + "、".join(f"{defs.CN_NAME.get(k, k)} ×{v:.1f}" for k, v in top))

    print("")
    print("=" * 72)
    print("布局：能改多少")
    print("=" * 72)
    hr = upgrades.headroom(board, p)
    print(f"布局理论上限 ×{hr['ratio']:.2f}（贴满最强协同也只有这么多）")
    total, placed = optimizer.optimize_full(board, p, weights, norm,
                                            packings=args.packings, iters=args.iters,
                                            seeds=1, init=args.init, ea=args.ea)
    print(f"优化后得分 {base.total:.4g} → {total:.4g}"
          f"（{(total / max(1e-9, base.total) - 1) * 100:+.1f}%）")
    before = {w.iid: (w.x, w.y) for w in board.placed()}
    moves = [(defs.CN_NAME.get(w.kind, w.kind), before[w.iid], (w.x, w.y))
             for w in placed if w.iid in before and before[w.iid] != (w.x, w.y)]
    for name, o, n in moves[:8]:
        print(f"  {name:8}({o[0]},{o[1]}) → ({n[0]},{n[1]})")

    print("")
    print("=" * 72)
    print("升级：比布局值钱得多")
    print("=" * 72)
    opts = [o for o in upgrades.options(board, p) if o.delta > 0]
    payable = [o for o in opts if o.cost == o.cost and o.cost > 0]
    payable.sort(key=lambda o: -(o.delta / o.cost))
    for o in payable[:5]:
        print(f"  {defs.CN_NAME.get(o.kind, o.kind):8}{o.action:22}"
              f"成本 {o.cost:>14,.0f}  收益 {o.delta / printed * 100:>7.1f}%")
    # 转生蓝图（未解锁的组件升级）
    bpr = [r for r in upgrades.blueprint_roi(board, p) if r["delta"] > 0]
    if bpr:
        print("  转生蓝图（靠转生解锁，改变产出手段）："
              + "、".join(f"{defs.CN_NAME.get(r['widget'], r['widget'])}.{r['special'][:12]}"
                          f" +{r['delta_pct']:.1f}%" for r in bpr[:3]))
    marks = sorted([o for o in opts if o.action == "mark+1"], key=lambda o: -o.delta)[:3]
    if marks:
        print("  Mark +1（不用 widgets 买，量级最大）："
              + "、".join(f"{defs.CN_NAME.get(o.kind, o.kind)} +{o.delta / printed * 100:.0f}%"
                         for o in marks))

    print("")
    print("=" * 72)
    print("Pocket 里的组件该不该放上来")
    print("=" * 72)
    unless = [w for w in board.widgets if w.pocket]
    if unless:
        tot_inc = sum(float(v) for v in (h.income_by_widget or {}).values()) or 1.0
        day = h.long_term[-1] if h.long_term else None
        day_tot = (sum(v for v in (day.by_widget or {}).values() if v > 0) or 1.0) if day else 1.0
        for w in unless:
            inc = float((h.income_by_widget or {}).get(w.kind, 0.0))
            d_share = ((day.by_widget or {}).get(w.kind, 0.0) / day_tot) if day else 0.0
            print(f"  {defs.CN_NAME.get(w.kind, w.kind):8}占格 {w.w}×{w.h}  "
                  f"累计占比 {inc / tot_inc * 100:5.1f}%  当日占比 {d_share * 100:5.1f}%"
                  + ("  ← 当日有收入，考虑放上来" if d_share > 0.02 else ""))
        board_all = save.load_board(args.save, include_pocket=True)
        n_all = optimizer.score_board(board_all, p, weights,
                                      optimizer.baseline_norm(board_all, p)).total
        print(f"  若把它们都放上棋盘（{len(board.placed()) + len(unless)} 台），"
              f"布局得分 {base.total:.4g} → {n_all:.4g}（{(n_all / max(1e-9, base.total) - 1) * 100:+.1f}%）")
        print("  → 用 `opt --keep-pocket` 把这些组件一起参与优化")
    else:
        print("  Pocket 是空的")

    print("")
    print("=" * 72)
    print("灵膏 / 主动意愿")
    print("=" * 72)
    salve_ws = [x for x in board.placed() if x.kind == "warp_salve"]
    if salve_ws:
        tier = getattr(args, "salve_tier", "steeping") or "steeping"
        lv = salve_ws[0].level
        amt = min(model.salve_capacity(tier, lv),
                  model.salve_sustainable_obols_per_hour(tier))
        acc = model.salve_hourly(tier, amt, printed or 1.0, 1.0, level=lv)
        print(f"灵膏（{tier}，1 次/小时）：{acc['obols_per_hour']:.1f} obol/小时，"
              f"消耗 {acc['seconds_of_production']:.0f} 秒产出（{acc['seconds_of_production'] / 3600 * 100:.0f}%）")
    units = it_mod.measured_units(h, lifetime=False)
    acts = active_mod.actions(board, p, inp, units, h)
    res = active_mod.allocate(acts, active_mod.Willingness(minutes_per_hour=args.minutes))
    print(f"主动玩法（{args.minutes:.0f} 分钟预算）："
          f"合计 {res['total'] / max(1e-30, printed):.0f} 秒产出/小时，"
          f"边际 {res['marginal_per_minute'] / max(1e-30, printed) * 60:.1f} 秒产出/小时·每分钟注意力")
    for c in res["chosen"][:4]:
        print(f"  {c['cn']:12}{c['count']:>5} 次  {c['minutes']:>4.1f} 分钟")
    return 0


def cmd_interaction(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    inp = _inputs(args)
    h = hist_mod.load(args.save)
    units = it_mod.measured_units(h, lifetime=args.lifetime)
    total = sum(model.channels(model.solve(board, p)).values())

    print(f"全盘产出 {total:.4g}；输入假设：点击 {inp.clicks_per_hour:.0f}/h、"
          f"击键 {inp.keys_per_hour:.0f}/h、滑动 {inp.slide_px_per_ms:.2f}px/ms {inp.slide_seconds_per_hour:.0f}s/h")
    print(f"幻境符拾取率（实测）{inp.obol_catch_ratio:.1%}；天气分布（实测）"
          f"{ {k: round(v, 3) for k, v in (p.weather_mix or {}).items()} }")
    print("")
    print("== 实测单位收益（存档 income ÷ 事件计数）==")
    print(f"{'组件':16}{'计数器':18}{'次数':>12}{'累计收入':>12}{'每次收益':>12}{'占全盘秒数':>12}")
    for k, r in sorted(units.items(), key=lambda t: -t[1]["per_event"]):
        if not r["events"]:
            continue
        secs = r["per_event"] / total if total else 0
        print(f"{defs.CN_NAME.get(k, k):14}{str(r['counter']):18}{r['events']:>12.0f}"
              f"{r['income']:>12.3g}{r['per_event']:>12.4g}{secs:>11.1f}s")
    print("")
    rows = it_mod.table(board, p, inp, units, h)
    hours = it_mod.active_hours(h)
    hourly_total = sum(r["value_per_hour"] for r in rows) or 1.0
    print(f"== 收入建模：实测每次收益 × 历史频率（活跃 {hours:.1f} 小时）==")
    print(f"{'组件':14}{'每次收益':>12}{'历史次/小时':>12}{'产出/小时':>14}{'占比':>8}"
          f"{'假设输入后':>14}  说明")
    for row in rows:
        share = row["value_per_hour"] / hourly_total * 100
        wi = row["whatif_value_per_hour"]
        print(f"{defs.CN_NAME.get(row['kind'], row['kind']):14}{row['per_event']:>12.4g}"
              f"{row['base_rate']:>12.4g}{row['value_per_hour']:>14.4g}{share:>7.1f}%"
              f"{('%.4g' % wi) if wi else '—':>14}  {row['note']}")
    owned = set()
    for w in board.placed():
        owned |= set(w.specials)
    eff = it_mod.unlock_effects(owned)
    print("")
    print("== 能力解锁（影响交互参数）==")
    for k, v in eff.items():
        print(f"  {k:28} {v}")
    for w in board.placed()[:6]:
        for u in it_mod.locked_unlocks(w.kind, owned)[:2]:
            print(f"  未解锁 {defs.CN_NAME.get(w.kind, w.kind)}: {u['id']} → {u['desc']}")

    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"units": units, "weather_mix": p.weather_mix, "inputs": inp.__dict__,
             "unlocks": eff,
             "table": rows, "active_hours": hours}, ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_active(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    inp = _inputs(args)
    units = it_mod.measured_units(hist_mod.load(args.save), lifetime=False)
    h = hist_mod.load(args.save)
    acts = active_mod.actions(board, p, inp, units, h)
    will = active_mod.Willingness(minutes_per_hour=args.minutes, patience=args.patience)
    res = active_mod.allocate(acts, will)
    total = sum(model.channels(model.solve(board, p)).values())

    print(f"主动意愿：每小时愿意投入 {args.minutes:.0f} 分钟（耐心 ×{args.patience:.2f} → "
          f"实际预算 {res['budget_minutes']:.0f} 分钟）")
    print("")
    print(f"{'动作':14}{'每次成本':>10}{'每次收益':>12}{'次/小时':>9}{'分钟/小时':>10}{'占比':>8}")
    for c in res["chosen"]:
        print(f"{c['cn']:14}{'':>10}{c['value'] / max(1, c['count']):>12.4g}"
              f"{c['count']:>9}{c['minutes']:>10.1f}"
              f"{c['value'] / max(1e-30, res['total']) * 100:>7.1f}%")
    print("")
    print(f"合计主动收益 {res['total']:.4g}/小时"
          f"（≈ 当前全盘 {res['total'] / max(1e-30, total):.2f} 秒产出，"
          f"即 {res['total'] / max(1e-30, total) / 3600 * 100:.1f}% 的每小时产出）")
    print(f"边际换算率 {res['marginal_per_minute']:.4g}/分钟 —— 再多 1 分钟注意力值这么多")
    print("")
    print("收益曲线（投入注意力 vs 收益）：")
    for row in active_mod.willingness_curve(acts):
        print(f"  {row['minutes']:>3} 分钟 → {row['value']:.4g}  (边际 {row['marginal']:.3g}/分钟)")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"chosen": res["chosen"], "total": res["total"],
             "marginal_per_minute": res["marginal_per_minute"],
             "actions": [a.__dict__ | {"value_per_minute": a.value_per_minute} for a in acts]},
            ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_salve(args) -> int:
    st = save.load_state(args.save)
    salve = st.get("salve") or {}
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    det = model.solve(board, p)
    salve_w = [x for x in board.placed() if x.kind == "warp_salve"]
    cur = sum(d.final for d in det.values())
    salve_wps = sum(det[x.iid].final for x in salve_w) if salve_w else 0.0
    inc = (st.get("statsIncome") or {}).get("byWidget", {}).get("warp_salve") or {}
    inc_v = hist_mod.num(inc) if inc else 0.0
    tot_inc = sum(hist_mod.num(v) for v in ((st.get("statsIncome") or {}).get("byWidget") or {}).values()) or 1.0

    print("灵膏状态：", "炼制中" if salve.get("cure") else "空闲（cure = null）")
    print(f"  方向 loadDirection = {salve.get('loadDirection')}")
    print(f"  报价 quote = {salve.get('quote')}")
    print(f"  filings = {salve.get('filings')}  spillCharges = {salve.get('spillCharges')}")
    cures = ((st.get("statsWidgetStats") or {}).get("warp_salve") or {}).get("cures")
    print(f"  生涯炼制次数 cures = {cures}")
    print("")
    print(f"模型口径：灵膏 WpS 贡献 = {salve_wps:.4g}（占总 {cur:.4g} 的 {salve_wps / max(1e-30, cur) * 100:.3f}%）")
    print(f"存档口径：statsIncome.byWidget.warp_salve = {inc_v:.3g}"
          f"（占累计收入 {inc_v / tot_inc * 100:.6f}%）")
    print("")
    print("结论：灵膏是**兑换器**，不产生 WpS；它把产出换成 obol（消耗产出）。")
    if salve_w:
        w = salve_w[0]
        print(f"它占 {w.w}×{w.h} = {w.w * w.h} 格；因为要留着换 obol，`--park-idle` 不会收走它。")
    print("")
    wps = sum(model.channels(model.solve(board, p)).values()) or 1.0
    lv = salve_w[0].level if salve_w else 25
    tier = args.tier
    cap = model.salve_capacity(tier, lv)
    obols = args.obols if args.obols is not None else cap
    sustainable = model.salve_sustainable_obols_per_hour(tier)
    cap_s = model.salve_capacity(tier, lv)
    if args.obols is None:
        obols = min(cap_s, sustainable)
    acc = model.salve_hourly(tier, obols, wps, args.per_hour, level=lv)
    print("")
    print(f"兑换账（档位 {tier}，{args.per_hour:g} 次/小时，每次 {acc['obols_per_exchange']:.2f} obol；"
          f"该档容量上限 {cap_s:.1f}、可持续 {sustainable:.1f} obol/小时）：")
    print(f"  每次投入 {acc['widgets_per_exchange']:.4g} 产出"
          f"（= {acc['widgets_per_exchange'] / wps:.0f} 秒产出）")
    print(f"  每小时投入 {acc['widgets_per_hour']:.4g} 产出"
          f"（= {acc['seconds_of_production']:.0f} 秒 = {acc['seconds_of_production'] / 3600:.2f} 小时产出）")
    print(f"  每小时净得 {acc['obols_per_hour']:.2f} obol；折算 WpS 损失 {acc['wps_drain']:.4g}/秒"
          f"（占全盘 {acc['wps_drain'] / wps * 100:.2f}%）")
    print("")
    print("炼制档位（源码 _C）：")
    print(f"  {'档位':10}{'时长':>8}{'倍率':>8}{'容量(obol)':>12}")
    for name, cfg in model.SALVE_TIERS.items():
        print(f"  {name:10}{cfg['work_min']:>6}min{cfg['mult']:>8.2f}"
              f"{model.salve_capacity(name):>12.2f}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            {"salve": salve, "wps": salve_wps, "income": inc_v,
             "tiers": model.SALVE_TIERS}, ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def cmd_history(args) -> int:
    h = hist_mod.load(args.save)
    passive, active = h.latest_passive_active()
    print(f"最近采样 WpS：{h.latest_wps():.4g}（passive {passive:.3g} / active {active:.3g}）")
    print(f"日线 {len(h.long_term)} 条，采样 {len(h.daily)} 条")
    print("")
    print("最近几天：")
    print(f"{'日期':12}{'avgWps':>12}{'peakWps':>12}{'active(h)':>10}{'totalEarned':>14}")
    for date, avg, peak, hours, earned in h.table(args.days):
        print(f"{date:12}{avg:>12.3g}{peak:>12.3g}{hours:>10.1f}{earned:>14.3g}")
    print("")
    print("占比（累计收入 statsIncome.byWidget）：")
    for k, v in sorted(h.shares("income").items(), key=lambda t: -t[1])[:10]:
        print(f"  {defs.CN_NAME.get(k, k):8}{k:16}{v * 100:6.1f}%")
    if h.long_term:
        print("")
        print(f"占比（{h.long_term[-1].date} 日线 avgWpsByWidget）：")
        for k, v in sorted(h.shares("daily", 1).items(), key=lambda t: -t[1])[:10]:
            print(f"  {defs.CN_NAME.get(k, k):8}{k:16}{v * 100:6.1f}%")
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(hist_mod.to_json(h, args.days))
        print("")
        print(f"已写入 {args.json}")
    return 0


def cmd_upgrade(args) -> int:
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    p = _params(args, board)
    total = sum(model.channels(model.solve(board, p)).values())
    hr = upgrades.headroom(board, p)
    opts = [o for o in upgrades.options(board, p) if o.delta > 0
            and abs(o.delta) / total * 100 >= args.min_pct]

    print("当前总产出 {:.4g}".format(total))
    print("布局理论天花板 ×{:.2f}（每台都贴满最强协同也就这么多；实际可做到的更少）".format(hr["ratio"]))
    print("")
    payable = [o for o in opts if o.cost == o.cost and o.cost > 0]
    unpriced = [o for o in opts if not (o.cost == o.cost and o.cost > 0)]

    print("== 可买的（按 每单位成本增量 排序）==")
    print("{:<16}{:<24}{:>16}{:>12}{:>10}".format("组件", "操作", "成本", "产出增量", "相对"))
    for o in payable[:args.top]:
        print("{:<16}{:<24}{:>16,.0f}{:>12.4g}{:>9.1f}%".format(
            defs.CN_NAME.get(o.kind, o.kind), o.action + (" " + o.note if o.note else ""),
            o.cost, o.delta, o.delta / total * 100))

    print("")
    print("== 不用 widgets 买的（量级最大，注意先看）==")
    for o in unpriced[:args.top]:
        print("{:<16}{:<24}{:>16}{:>12.4g}{:>9.1f}%".format(
            defs.CN_NAME.get(o.kind, o.kind), o.action, "—", o.delta, o.delta / total * 100))

    if args.blueprints:
        bpr = upgrades.blueprint_roi(board, p)
        print("")
        print("== 未解锁的转生蓝图（改变产出手段，不花 widgets）==")
        if not bpr:
            print("  全部已解锁，或对应组件不在盘上")
        for r in bpr[:args.top]:
            tag = "机制型" if r["mechanic"] else f"{r['delta_pct']:+7.2f}%"
            print(f"  {r['salvage']:24}→ {defs.CN_NAME.get(r['widget'], r['widget']):8}"
                  f"{r['special']:32}{tag:>9}  {r.get('note', '')}")
    if args.json:
        import json as _json
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        io.open(args.json, "w", encoding="utf-8").write(_json.dumps(
            [{"kind": o.kind, "action": o.action,
              "cost": None if o.cost != o.cost else o.cost,
              "delta": o.delta, "deltaPct": o.delta / total * 100, "note": o.note}
             for o in opts], ensure_ascii=False, indent=1))
        print("")
        print("已写入 " + args.json)
    return 0


def render_ascii(board) -> str:
    grid = [["." for _ in range(board.cols)] for _ in range(board.rows)]
    for w in board.placed():
        tag = defs.SHORT.get(w.kind, "??")
        for i, j in [(i, j) for i in range(w.w) for j in range(w.h)]:
            x, y = w.x + i, w.y + j
            if 0 <= x < board.cols and 0 <= y < board.rows:
                grid[y][x] = tag if (i, j) == (0, 0) else "·"
    lines = ["     " + " ".join(f"x{x}" for x in range(board.cols))]
    for y, row in enumerate(grid):
        lines.append(f"y{y}   " + " ".join(f"{c:<2}" for c in row))
    return "\n".join(lines)


def cmd_newsolve(args) -> int:
    """新版公式：各组件自身/协同/合计 & 冲压机协同分解"""
    board = save.load_board(args.save, include_pocket=not args.no_pocket)
    st = save.load_state(args.save)
    sol = newver.solve(board, st)
    det = sol["details"]
    print(f"新版公式：总 {sol['total']:.4g}（相对量；全局乘数已归一）")
    print(f"linkStrength={sol['link_strength']:.2f}  diagonal={sol['diagonal']}  "
          f"attunement×={sol['attunement_mult']:.2f}")
    print(f"\n{'组件':<16}{'own':>11}{'rate':>8}{'bonus':>11}{'final':>11}{'占比':>8}")
    tot = sol["total"] or 1.0
    for iid, d in sorted(det.items(), key=lambda kv: -kv[1]["final"]):
        print(f"{d['kind']:<16}{d['own']:11.3e}{d['rate']:8.2f}{d['bonus']:11.3e}"
              f"{d['final']:11.3e}{d['final'] / tot * 100:7.1f}%")
    cs = newver.cut_synergy(board, st)
    for iid, r in cs.items():
        print(f"\n冲压机每次切割的协同 = {r['per_cut_bonus']:.4e}（Σ邻居final={r['sum']:.3e}）")
        for k, v in sorted(r["parts"], key=lambda kv: -kv[1]):
            print(f"   {k:<16}{v:11.3e}  {r['share'][k] * 100:5.1f}%")
    return 0


def cmd_echo(args) -> int:
    """券 → 余响（Echoes）计算 + 合并建议"""
    st = save.load_state(args.save)
    c = st.get("coupons") or {}
    book = c.get("book") or []
    scraps = int(c.get("scraps") or 0)
    tot = 0
    print(f"券册 {len(book)} 张，scraps={scraps}")
    print(f"{'type':<9}{'pct':>5}  {'site':<11}{'余响':>6}  备注")
    for x in sorted(book, key=lambda y: -(y.get("pct") or 0)):
        v = newver.coupon_echo(x)
        tot += v
        note = "Piecework(5 scraps 合成；→ +3~12% 或 99→100%)" if x.get("siteId") == "splice" else ""
        if x.get("forItem") or x.get("siteId") == "promo":
            note = "不可投灰域"
        print(f"{str(x.get('type')):<9}{x.get('pct', 0):>5}  {str(x.get('siteId')):<11}{v:>6}  {note}")
    print(f"合计直接投灰域 = {tot} 余响（≈ {tot / newver.ECHO_DRAW_COST:.1f} 抽）；"
          f"scraps 投掉 +{scraps * newver.ECHO_SCRAP}")
    print("Piecework 阈值：basic ≥ %d%%、premium ≥ %d%%（低于它就直接投 35）" %
          (newver.PIECEWORK_THRESHOLD["basic"], newver.PIECEWORK_THRESHOLD["premium"]))
    return 0


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="wlayout")
    ap.add_argument("--version", action="version",
                    version=f"wlayout {__version__} (Widget Idle {__version__})")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--save")
        sp.add_argument("--no-pocket", action="store_true")
        sp.add_argument("--kappa", help="kappa json 路径")
        sp.add_argument("--calibrate", action="store_true", help="用内建观察值现场校准")
        sp.add_argument("--ipf", action="store_true",
                        help="用迭代拟合(IPF)算 kappa；默认是闭式归因")
        sp.add_argument("--obs", help='观察占比，如 "nut_cutter=.30,water=.22,char_crusher=.12"')
        sp.add_argument("--obs-source", default="daily", choices=["daily", "income"],
                        help="从存档取占比的口径：income=累计收入 / daily=日线")
        sp.add_argument("--obs-days", type=int, default=1, help="daily 口径取最近几天")
        sp.add_argument("--no-obs-from-save", action="store_true", help="不读存档，用内建默认占比")
        sp.add_argument("--pps", type=float, help="总 WpS（默认读存档最后一个采样）")
        sp.add_argument("--salve-tier", default="steeping", choices=list(model.SALVE_TIERS),
                        help="灵膏兑换档位（只影响那行账）")
        sp.add_argument("--weather-mix",
                        help='幻境天气分布，如 "breach=.3,unstable=.4,seeping=.3"（默认 35/30/20/10/5）')

    s = sub.add_parser("sim", help="模拟当前布局")
    common(s)
    s.add_argument("--json")
    s.add_argument("--precise", action="store_true", help="打印全精度（科学计数法）")
    s.set_defaults(func=cmd_sim)

    c = sub.add_parser("calibrate", help="用观察占比校准")
    c.add_argument("--save")
    c.add_argument("--no-pocket", action="store_true")
    c.add_argument("--obs", help="观察占比；不给就从存档 statsIncome.byWidget 读")
    c.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    c.add_argument("--obs-days", type=int, default=1)
    c.add_argument("--json")
    c.set_defaults(func=cmd_calibrate)

    w = sub.add_parser("watch", help="看后台采样器测到的真实操作频率")
    w.add_argument("--log", default=watch_mod.DEFAULT_LOG)
    w.add_argument("--window", type=int, default=15, help="取最近多少次采样的中位数")
    w.add_argument("--top", type=int, default=20)
    w.add_argument("--json")
    w.add_argument("--clicks-per-hour", type=float)
    w.add_argument("--keys-per-hour", type=float)
    w.add_argument("--slide-px-per-ms", type=float)
    w.add_argument("--slide-seconds-per-hour", type=float)
    w.add_argument("--jumps-per-hour", type=float)
    w.add_argument("--spins-per-hour", type=float)
    w.set_defaults(func=cmd_watch)

    asc = sub.add_parser("ascension", help="转生永久加成（salvage）及是否接入")
    asc.add_argument("--save")
    asc.set_defaults(func=cmd_ascension)

    vr = sub.add_parser("variants", help="幻境/教义变体（互斥组）及组合对比")
    vr.add_argument("--save")
    vr.add_argument("--compare", action="store_true", help="对每种组合跑一次优化比较")
    vr.add_argument("--objective", default="balanced", choices=list(optimizer.OBJECTIVES))
    vr.add_argument("--packings", type=int, default=40)
    vr.add_argument("--iters", type=int, default=300)
    vr.add_argument("--no-pocket", action="store_true")
    vr.add_argument("--kappa")
    vr.add_argument("--calibrate", action="store_true")
    vr.add_argument("--obs")
    vr.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    vr.add_argument("--obs-days", type=int, default=1)
    vr.add_argument("--no-obs-from-save", action="store_true")
    vr.add_argument("--pps", type=float)
    vr.add_argument("--weather-mix")
    vr.set_defaults(func=cmd_variants)

    fl = sub.add_parser("flags", help="存档里的能力开关及其模型影响")
    fl.add_argument("--save")
    fl.add_argument("--json")
    fl.set_defaults(func=cmd_flags)

    ex = sub.add_parser("expect", help="不改摆法：自动解析各机制的期望触发频率")
    ex.add_argument("--save")
    ex.add_argument("--log", default=watch_mod.DEFAULT_LOG)
    ex.add_argument("--window", type=int, default=15)
    ex.add_argument("--intensity", type=float, default=1.0)
    ex.add_argument("--top", type=int, default=25)
    ex.add_argument("--kwargs", action="store_true", help="（兼容占位）")
    ex.add_argument("--json")
    # 复用通用参数
    for a in ("--kappa", "--obs", "--weather-mix", "--pps"):
        ex.add_argument(a, default=None)
    ex.add_argument("--no-pocket", action="store_true")
    ex.add_argument("--calibrate", action="store_true")
    ex.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    ex.add_argument("--obs-days", type=int, default=1)
    ex.add_argument("--no-obs-from-save", action="store_true")
    for a in ("--clicks-per-hour", "--keys-per-hour", "--slide-px-per-ms",
              "--slide-seconds-per-hour", "--jumps-per-hour", "--spins-per-hour"):
        ex.add_argument(a, type=float)
    ex.set_defaults(func=cmd_expect)

    lc = sub.add_parser("localcheck", help="检查当前布局是不是局部最优")
    lc.add_argument("--save")
    lc.add_argument("--no-pocket", action="store_true")
    lc.add_argument("--kappa")
    lc.add_argument("--calibrate", action="store_true")
    lc.add_argument("--obs")
    lc.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    lc.add_argument("--obs-days", type=int, default=1)
    lc.add_argument("--no-obs-from-save", action="store_true")
    lc.add_argument("--pps", type=float)
    lc.add_argument("--weather-mix")
    lc.add_argument("--objective", default="balanced", choices=list(optimizer.OBJECTIVES))
    lc.add_argument("--top", type=int, default=8)
    lc.add_argument("--cold-runs", type=int, default=2)
    lc.add_argument("--iters", type=int, default=600)
    lc.set_defaults(func=cmd_localcheck)

    us = sub.add_parser("usage", help="使用习惯：时长/时段/停留/窗口份额/特色统计")
    us.add_argument("--save")
    us.add_argument("--log", default=watch_mod.DEFAULT_LOG)
    us.add_argument("--window", type=int, default=15)
    us.add_argument("--days", type=int, default=7)
    us.add_argument("--top", type=int, default=12)
    us.add_argument("--lifetime", action="store_true")
    us.add_argument("--json")
    us.set_defaults(func=cmd_usage)

    wi = sub.add_parser("whereis", help="自动识别存档位置（含跨平台/Proton 候选）")
    wi.add_argument("--top", type=int, default=6)
    wi.set_defaults(func=cmd_whereis)

    ins = sub.add_parser("inspect", help="盘点存档里还能解析出什么")
    ins.add_argument("--save")
    ins.add_argument("--top", type=int, default=25)
    ins.add_argument("--json")
    ins.set_defaults(func=cmd_inspect)

    sg = sub.add_parser("segments", help="历史按跳变分段，分段看 PPS 构成")
    sg.add_argument("--save")
    sg.add_argument("--source", default="daily", choices=["daily", "samples"],
                    help="用日线（稳）还是原始采样（密）")
    sg.add_argument("--jump", type=float, default=1.0, help="跳变阈值（log10 倍数）")
    sg.add_argument("--top", type=int, default=6, help="每段列几个组件（0=不列）")
    sg.add_argument("--json")
    sg.set_defaults(func=cmd_segments)

    pt = sub.add_parser("participation", help="参与强度：哪些机制要主动、值多少钱")
    pt.add_argument("--save")
    pt.add_argument("--no-pocket", action="store_true")
    pt.add_argument("--kappa")
    pt.add_argument("--calibrate", action="store_true")
    pt.add_argument("--obs")
    pt.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    pt.add_argument("--obs-days", type=int, default=1)
    pt.add_argument("--no-obs-from-save", action="store_true")
    pt.add_argument("--pps", type=float)
    pt.add_argument("--weather-mix")
    pt.add_argument("--intensity", type=float, default=1.0)
    pt.add_argument("--clicks-per-hour", type=float)
    pt.add_argument("--keys-per-hour", type=float)
    pt.add_argument("--slide-px-per-ms", type=float)
    pt.add_argument("--slide-seconds-per-hour", type=float)
    pt.add_argument("--jumps-per-hour", type=float)
    pt.add_argument("--spins-per-hour", type=float)
    pt.add_argument("--json")
    pt.set_defaults(func=cmd_participation)

    va = sub.add_parser("validate", help="用日线分项产出验证模型占比")
    va.add_argument("--save")
    va.add_argument("--no-pocket", action="store_true")
    va.add_argument("--kappa")
    va.add_argument("--calibrate", action="store_true")
    va.add_argument("--obs")
    va.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    va.add_argument("--obs-days", type=int, default=1)
    va.add_argument("--no-obs-from-save", action="store_true")
    va.add_argument("--pps", type=float)
    va.add_argument("--weather-mix")
    va.add_argument("--days", type=int, default=5)
    va.add_argument("--json")
    va.set_defaults(func=cmd_validate)

    stg = sub.add_parser("strategy", help="跑一个完整最优策略（布局+变体+升级+转生+Pocket+灵膏+玩法）")
    stg.add_argument("--save")
    stg.add_argument("--objective", default="balanced", choices=list(optimizer.OBJECTIVES))
    stg.add_argument("--packings", type=int, default=60)
    stg.add_argument("--iters", type=int, default=500)
    stg.add_argument("--runs", type=int, default=1)
    stg.add_argument("--minutes", type=float, default=10.0)
    stg.add_argument("--salve-tier", default="steeping", choices=list(model.SALVE_TIERS))
    stg.add_argument("--no-pocket", action="store_true")
    stg.add_argument("--kappa")
    stg.add_argument("--calibrate", action="store_true")
    stg.add_argument("--obs")
    stg.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    stg.add_argument("--obs-days", type=int, default=1)
    stg.add_argument("--no-obs-from-save", action="store_true")
    stg.add_argument("--pps", type=float)
    stg.add_argument("--weather-mix")
    stg.set_defaults(func=cmd_strategy)

    ad = sub.add_parser("advice", help="一眼看完：布局/升级/灵膏/主动玩法")
    for a in ("--save", "--kappa", "--obs", "--weather-mix", "--json"):
        pass
    ad.add_argument("--save")
    ad.add_argument("--no-pocket", action="store_true")
    ad.add_argument("--kappa")
    ad.add_argument("--calibrate", action="store_true")
    ad.add_argument("--obs")
    ad.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    ad.add_argument("--obs-days", type=int, default=1)
    ad.add_argument("--no-obs-from-save", action="store_true")
    ad.add_argument("--pps", type=float)
    ad.add_argument("--weather-mix")
    ad.add_argument("--must-include", default="")
    ad.add_argument("--must-adjacent", default="")
    ad.add_argument("--forbid", default="")
    ad.add_argument("--prefer", default="")
    ad.add_argument("--init", default="paper", choices=["current", "order", "paper"])
    ad.add_argument("--ea", type=int, default=100)
    ad.add_argument("--packings", type=int, default=60)
    ad.add_argument("--iters", type=int, default=400)
    ad.add_argument("--minutes", type=float, default=10.0)
    ad.add_argument("--salve-tier", default="steeping", choices=list(model.SALVE_TIERS))
    ad.add_argument("--clicks-per-hour", type=float)
    ad.add_argument("--keys-per-hour", type=float)
    ad.add_argument("--slide-px-per-ms", type=float)
    ad.add_argument("--slide-seconds-per-hour", type=float)
    ad.add_argument("--jumps-per-hour", type=float)
    ad.add_argument("--spins-per-hour", type=float)
    ad.set_defaults(func=cmd_advice)

    ia = sub.add_parser("interaction", help="各组件：输入速度/概率/单位收益")
    ia.add_argument("--save")
    ia.add_argument("--no-pocket", action="store_true")
    ia.add_argument("--kappa")
    ia.add_argument("--calibrate", action="store_true")
    ia.add_argument("--obs")
    ia.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    ia.add_argument("--obs-days", type=int, default=1)
    ia.add_argument("--no-obs-from-save", action="store_true")
    ia.add_argument("--pps", type=float)
    ia.add_argument("--weather-mix")
    ia.add_argument("--lifetime", action="store_true", help="用生涯累计计数")
    ia.add_argument("--clicks-per-hour", type=float)
    ia.add_argument("--keys-per-hour", type=float)
    ia.add_argument("--slide-px-per-ms", type=float)
    ia.add_argument("--slide-seconds-per-hour", type=float)
    ia.add_argument("--jumps-per-hour", type=float)
    ia.add_argument("--spins-per-hour", type=float)
    ia.add_argument("--json")
    ia.set_defaults(func=cmd_interaction)

    ac = sub.add_parser("active", help="主动意愿：注意力预算怎么分配最划算")
    ac.add_argument("--save")
    ac.add_argument("--no-pocket", action="store_true")
    ac.add_argument("--kappa")
    ac.add_argument("--calibrate", action="store_true")
    ac.add_argument("--obs")
    ac.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    ac.add_argument("--obs-days", type=int, default=1)
    ac.add_argument("--no-obs-from-save", action="store_true")
    ac.add_argument("--pps", type=float)
    ac.add_argument("--weather-mix")
    ac.add_argument("--minutes", type=float, default=10.0, help="每小时愿意投入的注意力分钟")
    ac.add_argument("--patience", type=float, default=1.0, help="耐心系数（<1 只做高性价比）")
    ac.add_argument("--clicks-per-hour", type=float)
    ac.add_argument("--keys-per-hour", type=float)
    ac.add_argument("--slide-px-per-ms", type=float)
    ac.add_argument("--slide-seconds-per-hour", type=float)
    ac.add_argument("--jumps-per-hour", type=float)
    ac.add_argument("--spins-per-hour", type=float)
    ac.add_argument("--json")
    ac.set_defaults(func=cmd_active)

    sv = sub.add_parser("salve", help="灵膏：状态、兑换档位、WpS 贡献")
    sv.add_argument("--save")
    sv.add_argument("--no-pocket", action="store_true")
    sv.add_argument("--kappa")
    sv.add_argument("--calibrate", action="store_true")
    sv.add_argument("--obs")
    sv.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    sv.add_argument("--obs-days", type=int, default=1)
    sv.add_argument("--no-obs-from-save", action="store_true")
    sv.add_argument("--pps", type=float)
    sv.add_argument("--weather-mix")
    sv.add_argument("--tier", default="steeping", choices=list(model.SALVE_TIERS))
    sv.add_argument("--obols", type=float, default=None, help="每次兑换的 obol 数（默认取该档上限）")
    sv.add_argument("--per-hour", type=float, default=1.0, help="每小时兑换次数（默认 1）")
    sv.add_argument("--json")
    sv.set_defaults(func=cmd_salve)

    u = sub.add_parser("upgrade", help="升级 ROI：等级/刻印/特殊/教义 谁最划算")
    u.add_argument("--save")
    u.add_argument("--no-pocket", action="store_true")
    u.add_argument("--kappa")
    u.add_argument("--calibrate", action="store_true")
    u.add_argument("--obs")
    u.add_argument("--obs-source", default="daily", choices=["daily", "income"])
    u.add_argument("--obs-days", type=int, default=1)
    u.add_argument("--no-obs-from-save", action="store_true")
    u.add_argument("--pps", type=float)
    u.add_argument("--top", type=int, default=15)
    u.add_argument("--min-pct", type=float, default=0.0, help="只显示相对提升 ≥ 该百分比的项")
    u.add_argument("--blueprints", action="store_true", help="列出未解锁的转生蓝图收益")
    u.add_argument("--json")
    u.set_defaults(func=cmd_upgrade)

    h = sub.add_parser("history", help="看存档里的历史数据")
    h.add_argument("--save")
    h.add_argument("--days", type=int, default=7)
    h.add_argument("--json")
    h.set_defaults(func=cmd_history)

    r = sub.add_parser("render", help="渲染当前布局 PNG")
    common(r)
    r.add_argument("--out", default="out/board.png")
    r.add_argument("--title")
    r.add_argument("--show-observed", action="store_true")
    r.add_argument("--no-sprites", action="store_true", help="不用 assets/tiles 里的贴图")
    r.add_argument("--palette", help="配色板（默认读存档 settings.colorPalette）")
    r.add_argument("--sprite-inset", type=float, default=0.06,
                   help="贴图相对格子的内缩（0=铺满，0.1=留白）")
    r.add_argument("--fit", default="cover", choices=["cover", "contain", "stretch"],
                   help="贴图适配：cover=裁切填满（默认，不变形）/ contain=留白 / stretch=拉伸")
    r.set_defaults(func=cmd_render)

    o = sub.add_parser("opt", help="优化布局")
    common(o)
    o.add_argument("--objective", default="balanced", choices=list(optimizer.OBJECTIVES))
    o.add_argument("--budget", type=int, default=600, help="（保留兼容，不再使用）")
    o.add_argument("--iters", type=int, default=1600, help="模拟退火步数")
    o.add_argument("--runs", type=int, default=3, help="细调起点数")
    o.add_argument("--auto-pocket", action="store_true",
                   help="装不下时自动选出该留在 Pocket 的那一台")
    o.add_argument("--must-include", default="", help="必须上盘的组件，逗号分隔")
    o.add_argument("--must-adjacent", default="", help='必须相邻的配对，如 "water:clipboard;water:load"')
    o.add_argument("--forbid", default="", help="不许上盘的组件，逗号分隔")
    o.add_argument("--prefer", default="", help='偏好加权，如 "warp_:2.0"（前缀匹配）')
    o.add_argument("--cold", action="store_true",
                   help="不把当前布局作为起点，用来检验现有布局有多好")
    o.add_argument("--init", default="paper", choices=["current", "order", "paper"],
                   help="初始解：paper=纯随机 EA 取优后贪心解码（WireMask-BBO 做法）")
    o.add_argument("--ea", type=int, default=100, help="随机初始解的 EA 轮数")
    o.add_argument("--park-idle", action="store_true",
                   help="把零产出组件（如灵膏）收回 Pocket，腾出格子")
    o.add_argument("--packings", type=int, default=200,
                   help="枚举的形状拼法上限（0 = 只在当前摆法上搜索）")
    o.add_argument("--topk", type=int, default=3)
    o.add_argument("--keep-pocket", action="store_true", help="Pocket 里的组件也算进棋盘")
    o.add_argument("--render", help="最优布局的 PNG 输出路径")
    o.add_argument("--json")
    o.set_defaults(func=cmd_opt)

    ns = sub.add_parser("newsolve", help="新版公式：各组件自身/协同/合计 + 冲压机协同分解")
    common(ns)
    ns.set_defaults(func=cmd_newsolve)

    ec = sub.add_parser("echo", help="优惠券投入灰域的余响(Echoes)计算 + 合成建议")
    ec.add_argument("--save")
    ec.set_defaults(func=cmd_echo)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
