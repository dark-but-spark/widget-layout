#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主动意愿模型：只有「必须盯着做」的操作才进这张表

按你的口径，**背景可触发**的不算主动：
  · 粉碎机打字（在任何地方打字都算）→ 后台
  · 冲压点击（任何位置点都算）      → 后台
这些只影响 `interaction.py` 的产出，不消耗"注意力"。

必须主动盯着做的（进本模型）：
  · 滑杆甩动（要看屏幕、按速度给功率）
  · 老虎机转盘 / 蓄力 Overdrive（要盯住结果、按住蓄力）
  · 幻境符拾取（要在窗口里点掉）
  · 占候仪喂 Obol（要按住引导天气）
  · 番茄钟到点回收（要卡时间）
  · 恐龙跳跃/特技（要看跑道）

模型：给「每小时愿意投入的注意力分钟数」和每个动作的「专注成本」，
按 单位注意力收益 做贪心分配；输出最优动作组合、总收益、以及**边际换算率**
（"再多花 1 分钟注意力能多赚多少"）——这个换算率就是你的主动意愿价格。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import interaction as it
from . import model


@dataclass
class Action:
    key: str
    cn: str
    seconds: float                 # 一次动作占用的秒数（含瞄准/等待）
    value_per_use: float           # 一次动作的产出（WpS 口径，折算成"秒产出"）
    max_per_hour: float            # 每小时最多能做几次
    attention: float = 1.0         # 专注成本系数（1=全程盯；0.3=余光）
    note: str = ""

    @property
    def value_per_minute(self) -> float:
        return self.value_per_use / max(1e-9, self.seconds / 60.0) * self.attention

    @property
    def max_seconds(self) -> float:
        return self.seconds * self.max_per_hour


@dataclass
class Willingness:
    minutes_per_hour: float = 10.0     # 每小时愿意花多少分钟做主动操作
    patience: float = 1.0              # 耐心：<1 只做高性价比的，>1 愿意做低收益的
    min_rate: float = 0.0              # 低于这个"每秒收益"就不做

    def __post_init__(self):
        self.minutes_per_hour = max(0.0, float(self.minutes_per_hour))
        self.patience = max(0.01, float(self.patience))


def actions(board, params: model.Params | None = None,
            inp: it.Inputs | None = None, units: dict | None = None,
            hist=None) -> list[Action]:
    """
    把当前棋盘上「需要主动」的组件换算成动作清单。

    `units` = interaction.measured_units(hist)：有实测「每次事件收益」就优先用，
    没有的（比如滑杆甩动）才退回公式估算。
    """
    params = params or model.Params()
    inp = inp or it.Inputs()
    units = units or {}
    det = model.solve(board, params)
    board_wps = sum(d.final for d in det.values()) or 1.0
    out: list[Action] = []

    def measured(kind: str) -> float:
        """
        每次事件的收益，**换算到当前量级**：

        实测的 per_event 是"累计收入 ÷ 事件数"，跨了整个存档历史（WpS 涨了几十个数量级），
        直接拿来和现在的全盘产出比会失真。这里用
            per_event_now = 该组件当前产出 ÷ 其历史事件频率
        —— 同一套频率假设下把单位收益归一到"现在"。
        """
        per = float((units.get(kind) or {}).get("per_event") or 0.0)
        if hist is None:
            return per
        rate = it.historic_rate(kind, hist)
        cur = sum(d.final for d in det.values() if d.kind == kind)
        if rate > 0 and cur > 0:
            return cur / rate
        return per

    for w in board.placed():
        if w.kind == "thermal_slider":
            power = it.slider_power(inp.slide_px_per_ms)
            # 甩一下：0.8 秒，功率倍率作用在自身秒产出上
            per_use = det[w.iid].final * 0.8 * (power - 1.0)
            out.append(Action("slider", "滑杆甩动", 0.8, per_use,
                              max_per_hour=300, attention=0.6,
                              note=f"速度 {inp.slide_px_per_ms:.2f}px/ms → ×{power:.2f}"))
        elif w.kind == "warp_machine":
            ev = it.machine_ev_analytic(overdrive=0.5, void_sieve=True)
            per = measured("warp_machine") or ev * board_wps
            out.append(Action("machine", "老虎机转动", 3.0, per,
                              max_per_hour=200, attention=0.8,
                              note=f"实测 {per:.3g}/次（模型 EV {ev:.2f}×全盘秒产出）"))
        elif w.kind == "warp_augur":
            # 喂 Obol 引导天气：4 枚 → 收窄到 Incursion（40.49 秒 vs 期望 3.0 秒）
            gain = (model.AUGUR_SECONDS["incursion"] - 3.0) * board_wps
            out.append(Action("shepherd", "占候仪喂 Obol", 6.0, gain * 0.25,
                              max_per_hour=10, attention=1.0,
                              note="4 枚 Obol → 拨到 Incursion"))
        elif w.kind == "pomodoro":
            per = measured("pomodoro") or det[w.iid].final * 60.0
            out.append(Action("pomodoro", "番茄钟回收", 2.0, per,
                              max_per_hour=6, attention=0.5, note="到点手动收取"))
        elif w.kind == "dino":
            d = it.dino_points_per_hour(inp)
            per_jump = measured("dino") or (d["points_per_hour"] / max(1.0, inp.jumps_per_hour)
                                            * board_wps / 1e9)
            out.append(Action("dino", "恐龙跳跃", 0.35, per_jump,
                              max_per_hour=1200, attention=0.9,
                              note="跳跃/空中特技（实测/秒产出折算）"))

    # 幻境符拾取：所有棋盘都可能有（由采集率决定）
    obol_events = 60.0 * inp.obol_catch_ratio
    obol_value = board_wps * 0.02
    out.append(Action("obol", "幻境符拾取", 1.2, obol_value, max_per_hour=obol_events,
                      attention=0.7,
                      note=f"命中率 {inp.obol_catch_ratio:.0%}（实测可从 warp.obolsCaught 得到）"))
    out = [a for a in out if a.value_per_use > 0]
    out.sort(key=lambda a: -a.value_per_minute)
    return out


def allocate(acts: list[Action], will: Willingness) -> dict:
    """
    按「单位注意力收益」贪心分配注意力预算。

    预算 = minutes_per_hour × patience（耐心越高越愿意多花）。
    低于 min_rate 的动作不做。
    """
    budget_s = will.minutes_per_hour * will.patience * 60.0
    chosen: list[dict] = []
    total = 0.0
    used = 0.0
    for a in acts:
        if a.value_per_minute <= will.min_rate:
            continue
        room = min(a.max_per_hour, (budget_s - used) / max(1e-9, a.seconds))
        if room <= 0:
            break
        n = math.floor(room)
        if n <= 0:
            continue
        v = n * a.value_per_use
        chosen.append({"key": a.key, "cn": a.cn, "count": n,
                       "minutes": n * a.seconds / 60.0,
                       "value": v, "value_per_minute": a.value_per_minute,
                       "note": a.note})
        total += v
        used += n * a.seconds
    marginal = chosen[-1]["value_per_minute"] if chosen else 0.0
    return {"chosen": chosen, "total": total, "minutes": used / 60.0,
            "marginal_per_minute": marginal,
            "budget_minutes": will.minutes_per_hour * will.patience}


def willingness_curve(acts: list[Action], minutes=(0, 2, 5, 10, 20, 40, 60)) -> list[dict]:
    """不同注意力投入下的收益曲线（用于找"值不值得"的拐点）"""
    rows = []
    for m in minutes:
        w = Willingness(minutes_per_hour=m, patience=1.0)
        r = allocate(acts, w)
        rows.append({"minutes": m, "value": r["total"],
                     "marginal": r["marginal_per_minute"]})
    return rows
