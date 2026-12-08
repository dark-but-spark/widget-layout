#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""使用习惯：从存档里看「你实际怎么玩、哪些组件真在用」

存档里能直接读到的：

| 数据 | 位置 | 用途 |
|---|---|---|
| 逐日游戏时长 | `historyLongTerm[].activeMs` | 长线节奏 |
| **24 小时分布** | `statsWidgetStats.desk["hour:0..23"]` | 你几点玩、单日活跃小时 |
| 最长会话 | `desk.longestSessionMs` | 一次能肝多久 |
| **每台组件在每个格子的停留时长** | `statsSlotTenure[instanceId].banked{cell: ms}` | 换位习惯、哪些组件常被移动 |
| 每台组件的特色计数 | `statsWidgetStats[widget]` | 板材/按压/击键/下潜… |
| 滚动 24h 采样 | `historyDaily`（约 24h 缓冲） | 1h / 6h / 24h 窗口 PPS |
| 实时频率 | `out/watch.csv`（tools/watch.py） | 最近窗口内每组件事件数 |

注意：`historyDaily` 只是**最近 24 小时**的滚动缓冲，历史长线在 `historyLongTerm`。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from . import history as hist_mod
from . import save, watch as watch_mod

WINDOWS_H = (1.0, 6.0, 24.0)


def _now_ms(samples: list[dict]) -> int:
    ts = [int(e.get("timestamp") or 0) for e in samples if e.get("timestamp")]
    return ts[-1] if ts else int(time.time() * 1000)


def windows(hist) -> dict:
    """
    1h / 6h / 24h 窗口的 PPS 情况（来自 historyDaily 的滚动采样）。

    produced = ∫WpS dt（用相邻采样的梯形近似），也就是这段时间真正产出的量。
    """
    samples = [e for e in (hist.daily or []) if e.get("timestamp")]
    if not samples:
        return {}
    now = _now_ms(samples)
    out = {}
    for h in WINDOWS_H:
        lo = now - int(h * 3.6e6)
        pick = [e for e in samples if int(e["timestamp"]) >= lo]
        if not pick:
            continue
        wps = [float(e.get("wps") or 0) for e in pick]
        pas = [float(e.get("wpsPassive") or 0) for e in pick]
        act = [float(e.get("wpsActive") or 0) for e in pick]
        produced = 0.0
        for a, b in zip(pick, pick[1:]):
            dt = max(0.0, (int(b["timestamp"]) - int(a["timestamp"])) / 1000.0)
            produced += 0.5 * (float(a.get("wps") or 0) + float(b.get("wps") or 0)) * dt
        p_avg = sum(pas) / len(pas)
        a_avg = sum(act) / len(act)
        tot = p_avg + a_avg
        out[f"{h:g}h"] = {
            "hours": h, "samples": len(pick),
            "wps_avg": sum(wps) / len(wps), "wps_peak": max(wps),
            "wps_min": min(wps), "produced": produced,
            "passive_avg": p_avg, "active_avg": a_avg,
            "active_share": (a_avg / tot) if tot > 0 else 0.0,
        }
    return out


def hourly_playtime(st: dict) -> dict:
    """按小时（0-23）的累计游玩时长（来自 desk.hour:* 计数，单位毫秒）"""
    desk = ((st.get("statsWidgetStats") or {}).get("desk") or {})
    hours = {}
    for k, v in desk.items():
        if isinstance(k, str) and k.startswith("hour:") and isinstance(v, (int, float)):
            try:
                hours[int(k.split(":")[1])] = v / 3.6e6
            except ValueError:
                pass
    total = sum(hours.values())
    return {"by_hour": hours, "total_hours": total,
            "longest_session_h": float(desk.get("longestSessionMs") or 0) / 3.6e6,
            "peak_hour": max(hours, key=hours.get) if hours else None}


def daily_playtime(hist) -> list[dict]:
    """逐日游戏时长与产出（长线）"""
    return [{"date": d.date, "hours": d.hours, "avg_wps": d.avg_wps,
             "peak_wps": d.peak_wps, "earned": d.total_earned} for d in (hist.long_term or [])]


def slot_tenure(st: dict, top: int = 3) -> list[dict]:
    """每台组件在各格子的停留时长 → 换位习惯"""
    placed = {w.get("instanceId"): w for w in (st.get("placedWidgets") or [])}
    out = []
    for iid, rec in (st.get("statsSlotTenure") or {}).items():
        banked = {k: v / 3.6e6 for k, v in (rec.get("banked") or {}).items()}
        cur = rec.get("cell")
        since = rec.get("since") or 0
        cur_h = (time.time() * 1000 - since) / 3.6e6 if since else 0.0
        if cur:
            banked[cur] = banked.get(cur, 0.0) + max(0.0, cur_h)
        total = sum(banked.values())
        best = sorted(banked.items(), key=lambda t: -t[1])[:top]
        w = placed.get(iid) or {}
        out.append({"instanceId": iid,
                    "kind": w.get("widgetId") or iid[:6],
                    "level": w.get("level"),
                    "cell": cur, "hours_current": max(0.0, cur_h),
                    "hours_total": total, "top_cells": best,
                    "moves": len(banked)})
    out.sort(key=lambda r: -r["hours_total"])
    return out


def widget_counters(st: dict, lifetime: bool = False) -> list[dict]:
    """每台组件的「特色统计」（板材/按压/击键/下潜…）"""
    src = (st.get("statsLifetimeWidgetStats") if lifetime else st.get("statsWidgetStats")) or {}
    rows = []
    for kind, counters in src.items():
        num = {k: v for k, v in counters.items()
               if isinstance(v, (int, float)) and not isinstance(v, bool) and v}
        if not num:
            continue
        rows.append({"kind": kind, "counters": dict(sorted(num.items(),
                                                           key=lambda t: -t[1])[:8])})
    rows.sort(key=lambda r: -sum(r["counters"].values()))
    return rows


def window_usage_share(log_path: str | None = None, window: int = 15) -> dict:
    """
    最近窗口内每台组件的「事件份额」（需要 tools/watch.py 采样过）。

    份额 = 该组件所有计数器在这段时间的增量之和 ÷ 全部组件之和。
    """
    path = log_path or watch_mod.DEFAULT_LOG
    rate = watch_mod.rates(path, window)
    if not rate:
        return {}
    per_widget: dict[str, float] = {}
    for key, v in rate.items():
        widget = key.split(".")[0]
        per_widget[widget] = per_widget.get(widget, 0.0) + v
    total = sum(per_widget.values())
    if total <= 0:
        return {}
    return {k: v / total for k, v in sorted(per_widget.items(), key=lambda t: -t[1])}


def lifetime(st: dict) -> dict:
    """生涯总量：游玩时长、累计产出、光标移动、点击/板材/字符数"""
    def g(k, d=0.0):
        v = st.get(k)
        if isinstance(v, dict) and "mantissa" in v:      # {mantissa, exponent}
            return float(v["mantissa"]) * 10.0 ** float(v.get("exponent") or 0)
        return float(v) if isinstance(v, (int, float)) else d
    play_h = g("statsPlaytimeMs") / 3.6e6
    swept_px = g("cursorSweepPx")
    clicks = g("lifetimeCutterClicks")
    return {
        "playtime_h": play_h,
        "produced": g("statsLifetimeProduced"),
        "peak_wps": g("statsPeakWps"),
        "saved_wps": g("savedTotalWpS"),
        "saved_steady_wps": g("savedSteadyWpS"),
        "cursor_sweep_px": swept_px,
        "cursor_per_hour": (swept_px / play_h) if play_h > 0 else 0.0,
        "cutter_clicks": clicks,
        "plates_cut": g("lifetimePlatesCut"),
        "chars_crushed": g("lifetimeCharsCrushed"),
        "clicks_per_hour": (clicks / play_h) if play_h > 0 else 0.0,
        "chamber_background_ms": g("statsChamberBackgroundMs"),
        "chamber_play_ms": g("statsChamberPlayMs"),
    }


def loadouts(st: dict) -> list[dict]:
    """存档里的布局预设（boardLoadouts.slots）"""
    bl = st.get("boardLoadouts") or {}
    out = []
    for i, slot in enumerate(bl.get("slots") or []):
        if not isinstance(slot, dict):
            continue
        lay = slot.get("layout") or {}
        out.append({"index": i, "name": slot.get("name") or f"槽位{i+1}",
                    "widgets": len(lay), "layout": lay})
    return out


def wiring(fields: list[str], package_dir: str | None = None) -> dict:
    """每个存档字段被哪些模块引用了（自动扫描源码，不需要人工维护表）"""
    import io as _io
    d = package_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)))
    code = {}
    for f in os.listdir(d):
        if f.endswith(".py"):
            code[f] = _io.open(os.path.join(d, f), encoding="utf-8").read()
    return {k: sorted(f for f, src in code.items() if k in src) for k in fields}


# ---------------------------------------------------------------- 习惯字段（按组件分组）
# 键 = 存档 statsWidgetStats 里的计数器名；值 = 中文标签
HABITS: dict[str, list[tuple[str, str]]] = {
    "nut_cutter":   [("platesCut", "切出的板材"), ("feedHits", "精准送料命中"),
                     ("heatGauges", "热规累积"), ("longestStreak", "最长连击")],
    "clock":        [("overwinds", "过卷次数"), ("overwindMs", "过卷时长"),
                     ("minuteAlignments", "分针对齐"), ("hourAlignments", "时针对齐")],
    "char_crusher": [("charsCrushed", "粉碎字符"), ("mojibake", "乱码"),
                     ("heavyMojibake", "重度乱码"), ("ordersFinished", "完成工厂订单"),
                     ("bestSync", "最佳同步")],
    "jukebox":      [("listenedMs", "聆听时长"), ("eldritchUnspools", "异频释放"),
                     ("eldritchBlesses", "异频赐福")],
    "screen_time":  [("collects", "收取次数"), ("reactionShots", "反应喷发"),
                     ("reactionsIgnited", "点燃反应")],
    "loading_bar":  [("loadsFinished", "加载完成"), ("loadsFailed", "加载失败"),
                     ("stalls", "卡顿次数")],
    "clipboard":    [("pagesPrinted", "复印页数"), ("jobsFinished", "完成打印任务"),
                     ("faxesSent", "发出传真"), ("bestFaxMult", "最佳传真倍率")],
    "load":         [("peakLoad", "近期峰值负载"), ("deviations", "负载偏离")],
    "warp":         [("obolsCaught", "接住幻境符"), ("obolsMissed", "错过幻境符"),
                     ("obolsGained", "获得 obol"), ("obolsSpent", "花费 obol"),
                     ("touches", "幻境触碰")],
    "warp_machine": [("pulls", "拉杆次数"), ("biggestWin", "最大赢"), ("biggestLoss", "最大输")],
    "water":        [("pellets", "吃掉饲料"), ("treatsEaten", "吃掉珍馐"),
                     ("dives", "下潜次数"), ("deepestDiveM", "最深下潜"),
                     ("diveTravelM", "总下潜距离"), ("petted", "抚摸")],
    "weather":      [("catches", "找回失物"), ("balloonPokes", "气球戳破"),
                     ("lost:paperPlane", "丢失纸飞机"), ("lost:windsock", "丢失风向袋"),
                     ("lost:letter", "丢失信件")],
    "warp_salve":   [("cures", "灵膏炼制")],
    "chamber":      [("merges", "Chamber 合成")],
}


def habits(st: dict, lifetime: bool = False) -> list[dict]:
    """按组件列出「操作习惯」计数（只列真实存在的字段）"""
    src = (st.get("statsLifetimeWidgetStats") if lifetime else st.get("statsWidgetStats")) or {}
    out = []
    for widget, fields in HABITS.items():
        counters = src.get(widget) or {}
        rows = []
        for key, label in fields:
            v = counters.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                rows.append({"key": key, "label": label, "value": float(v)})
        # sky:* 之类的动态键也带上
        for key, v in counters.items():
            if isinstance(key, str) and key.startswith("sky:") and isinstance(v, (int, float)):
                rows.append({"key": key, "label": key.replace("sky:", "天气 "), "value": float(v)})
                break
        if rows:
            out.append({"widget": widget, "counters": rows})
    return out


def copier_frequency(st: dict, hours: float) -> dict:
    """
    复印机的「总复印频率」：复印页 + 打印任务 + 传真。

    幻境版（Dead Letter Office）发传真时不一定增加 pagesPrinted，
    所以按页面数 + 任务数 + 传真数合并成"复印事件"。
    """
    c = (st.get("statsWidgetStats") or {}).get("clipboard") or {}
    pages = float(c.get("pagesPrinted") or 0)
    jobs = float(c.get("jobsFinished") or 0)
    faxes = float(c.get("faxesSent") or 0)
    total = pages + jobs + faxes
    return {"pages": pages, "jobs": jobs, "faxes": faxes, "events": total,
            "per_hour": (total / hours) if hours > 0 else 0.0}
