#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
参与强度（participation）与「需要主动交互、影响产能」的机制清单

分三类触发方式：

| 类型 | 含义 | 例子 |
|---|---|---|
| `idle`  | 完全不用管，挂着就产 | 时钟/熵灯/天气/进度条的被动部分 |
| `background` | 后台顺手就能触发，不需要盯着 | 冲压点击（点哪都行）、粉碎机打字（在哪打都行） |
| `active` | **必须盯着做**，占注意力 | 滑杆甩动、老虎机、幻境符拾取、喂 Obol、番茄钟、恐龙跳跃… |

`Participation` 把「参与强度」作为一个标量：1.0 = 你的日常强度（= 存档里实测的事件频率），
`active` 类机制随强度线性缩放，`background` 类只给半量（顺手做，不太受状态影响），
`idle` 类完全不受影响。这样就能算「多肝一倍能多赚多少」。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import interaction as it
from . import model


@dataclass(frozen=True)
class Mechanic:
    key: str
    cn: str
    widget: str
    trigger: str            # idle / background / active
    unit: str               # 输入单位
    counter: str            # 存档里的计数器（证据）
    effect: str             # 怎么影响产能
    note: str = ""


# 机制清单：全部来自存档计数器 + 源码/升级描述
MECHANICS: list[Mechanic] = [
    Mechanic("cutter_click", "冲压点击", "nut_cutter", "background", "次",
             "platesCut", "每次切割 = Jle() 单位", "点哪都算；自动压机解锁后完全后台"),
    Mechanic("cutter_feed", "送料连击 / 热规", "nut_cutter", "semi", "次",
             "feedHits / heatGauges", "Perfect Feed 连击 + 热规溢出", "热规会自动累积（每 15s 结算）；有了自动送料后不用手动"),
    Mechanic("crusher_type", "粉碎机打字", "char_crusher", "background", "键",
             "charsCrushed", "每次击键累积 → k_t() 结算", "在哪打字都算"),
    Mechanic("crusher_mojibake", "乱码事件", "char_crusher", "background", "次",
             "mojibake / heavyMojibake", "额外事件奖励", "随机触发"),
    Mechanic("slider_slide", "滑杆甩动", "thermal_slider", "semi", "秒",
             "(无独立计数器)", "功率倍率 iRt() ×1~2", "有了巡航/前进四后会自动持续产出，手动甩只是加速"),
    Mechanic("clock_align", "时钟对齐", "clock", "idle", "次",
             "minuteAlignments / hourAlignments", "指针重合时的额外产出", "全自动，挂着就会触发"),
    Mechanic("clock_overwind", "过卷", "clock", "semi", "次",
             "overwinds / overwindMs", "过卷期间产能倍率", "要松手释放；解锁后能自己过卷"),
    Mechanic("water_feed", "喂食/抚摸", "water", "active", "次",
             "pellets / petted / treatsEaten", "水族箱产出倍率", "喂得越勤越高"),
    Mechanic("water_dive", "下潜", "water", "active", "次",
             "dives / deepestDiveM / diveTravelM", "深潜换奖励", "要控深度"),
    Mechanic("pomo_trip", "番茄钟出行", "pomodoro", "active", "次",
             "tripsCompleted / frozenSec", "到点回收已存产出", "要卡时间"),
    Mechanic("copy_pages", "复印节拍", "clipboard", "semi", "页",
             "pagesPrinted", "节拍 × 墨道 × 倍增", "自动跑；复制信息会加次数"),
    Mechanic("copy_fax", "传真", "clipboard", "idle", "次",
             "faxesSent / bestFaxMult", "Dead Letter 传真倍率", "日志确认是自动 bump 的"),
    Mechanic("load_deviation", "负载偏离", "load", "active", "次",
             "deviations / peakLoad", "偏离/平衡时的倍率（Duty Cycle ×3）", "要盯着调"),
    Mechanic("dino_jump", "恐龙跳跃", "dino", "active", "次",
             "jumps / obstacles / coins", "跳跃与特技加分（20/80）", "要看跑道"),
    Mechanic("screen_react", "熵灯反应", "screen_time", "active", "次",
             "collects / reactionsIgnited / reactionShots", "收集与反应链", "要点爆"),
    Mechanic("weather_catch", "天气收集", "weather", "active", "次",
             "catches / balloonPokes / lost:*", "收集品与增益", "要在窗口内点"),
    Mechanic("bar_stall", "进度条卡顿", "loading_bar", "active", "次",
             "stalls / loadsFinished / loadsFailed", "卡顿时修一下", "要处理"),
    Mechanic("machine_spin", "老虎机转动", "warp_machine", "semi", "次",
             "pulls / biggestWin / biggestLoss", "轮盘赔付（jackpot ×30，按期望算）", "可自动转；手动只影响节奏"),
    Mechanic("obol_catch", "幻境符拾取", "warp_augur", "active", "次",
             "warp.obolsCaught / obolsGained", "换 obol", "命中率 ~20%"),
    Mechanic("shepherd", "喂 Obol 引导天气", "warp_augur", "active", "次",
             "warp.sky:*", "改变天气分布 → 相位爆发变大", "要按住"),
    Mechanic("salve_cure", "灵膏兑换", "warp_salve", "active", "次",
             "cures", "产出 → obol（消耗）", "每小时 1 次"),
    Mechanic("jukebox_listen", "音乐盒播放", "jukebox", "idle", "分钟",
             "listenedMs", "被动产出倍率", "挂着播"),
    Mechanic("chamber_merge", "Chamber 合成", "chamber", "idle", "次",
             "merges", "产品在水族箱的 Chamber 里合并成「零食」，喂给鹦鹉螺换加成",
             "自动发生：Product merges 会掉零食，拖进缸里才吃"),
]

TRIGGER_CN = {"idle": "挂机/自动", "semi": "半自动", "background": "后台可触发",
              "active": "必须主动"}


@dataclass
class Participation:
    """参与强度：1.0 = 存档里的日常强度"""
    intensity: float = 1.0
    active_power: float = 1.0       # 主动类的缩放指数（1=线性）
    background_power: float = 0.5   # 后台类只给半量

    def scale(self, trigger: str) -> float:
        """
        参与强度 → 各机制的频率倍率。

        active      线性（要盯着做，肝就多）
        semi        0.7 次方：解锁后能自动跑，手动只是加速
        background  0.5 次方：顺手做，状态影响小
        idle        恒定（完全自动）
        """
        i = max(0.0, float(self.intensity))
        if trigger == "active":
            return i ** max(1e-9, self.active_power)
        if trigger == "semi":
            return i ** 0.7
        if trigger == "background":
            return 1.0 + (i - 1.0) * self.background_power
        return 1.0


def catalog() -> list[dict]:
    """机制清单（供 CLI 打印）"""
    return [{"key": m.key, "cn": m.cn, "widget": m.widget, "trigger": m.trigger,
             "trigger_cn": TRIGGER_CN[m.trigger], "unit": m.unit,
             "counter": m.counter, "effect": m.effect, "note": m.note}
            for m in MECHANICS]


def _rate_for(m: Mechanic, hist, inp: it.Inputs) -> float:
    """该机制当前的事件频率（次/小时）"""
    if m.key == "cutter_click":
        return inp.clicks_per_hour
    if m.key == "crusher_type":
        return inp.keys_per_hour
    if m.key == "slider_slide":
        return inp.slide_seconds_per_hour
    if m.key == "dino_jump":
        return inp.jumps_per_hour
    if m.key == "machine_spin":
        return inp.spins_per_hour
    if m.key == "obol_catch":
        return 60.0 * inp.obol_catch_ratio
    if hist is None:
        return 0.0
    return it.historic_rate(m.widget, hist)


def breakdown(board, params: model.Params | None = None, hist=None,
              inp: it.Inputs | None = None,
              part: Participation | None = None) -> list[dict]:
    """
    按机制拆解「参与强度 → 每小时收入」。

    每次收益优先用实测（`measured_units`），没有实测的机制只列清单不计钱。
    """
    params = params or model.Params()
    inp = inp or it.Inputs()
    part = part or Participation()
    units = it.measured_units(hist, lifetime=False) if hist is not None else {}
    det = model.solve(board, params)
    cur_out = {}
    for d in det.values():
        cur_out[d.kind] = cur_out.get(d.kind, 0.0) + d.final
    rows = []
    for m in MECHANICS:
        rate = _rate_for(m, hist, inp)
        u = units.get(m.widget) or {}
        per = float(u.get("per_event") or 0.0)
        # 把实测（跨整个历史的累计均值）归一到当前量级：当前产出 ÷ 历史事件频率
        hist_rate = it.historic_rate(m.widget, hist) if hist is not None else 0.0
        if hist_rate > 0 and cur_out.get(m.widget, 0.0) > 0:
            per = cur_out[m.widget] / hist_rate
        # 一个组件可能有多个机制，收益按计数器占比分摊
        counters = ((hist.widget_stats or {}).get(m.widget) or {}) if hist is not None else {}
        mine = sum(v for k, v in counters.items()
                   if isinstance(v, (int, float)) and k in m.counter) or 0.0
        all_counters = sum(v for v in counters.values() if isinstance(v, (int, float)) and v > 0) or 0.0
        share = (mine / all_counters) if all_counters > 0 else 0.0
        # 没有计数器/实测的机制，用公式兜底
        if per <= 0 and m.key == "slider_slide" and cur_out.get("thermal_slider", 0) > 0:
            power = it.slider_power(inp.slide_px_per_ms)
            per = cur_out["thermal_slider"] * (power - 1.0) / 3600.0
            share = 1.0
        scale = part.scale(m.trigger)
        value = per * share * rate * scale
        rows.append({
            "key": m.key, "cn": m.cn, "widget": m.widget, "trigger": m.trigger,
            "trigger_cn": TRIGGER_CN[m.trigger],
            "rate": rate * scale, "base_rate": rate,
            "per_event": per * share, "value_per_hour": value,
        })
    rows.sort(key=lambda r: -r["value_per_hour"])
    return rows


def intensity_curve(board, params=None, hist=None, inp=None,
                    levels=(0.0, 0.5, 1.0, 1.5, 2.0, 3.0)) -> list[dict]:
    """不同参与强度下的总收入（含被动部分）"""
    params = params or model.Params()
    passive = sum(model.channels(model.solve(board, params)).values())
    out = []
    for lv in levels:
        rows = breakdown(board, params, hist, inp, Participation(intensity=lv))
        active_val = sum(r["value_per_hour"] for r in rows)
        out.append({"intensity": lv, "passive": passive, "active": active_val,
                    "total": passive + active_val})
    return out


# ---------------------------------------------------------------- 期望频率（自动/半自动）
LOG_KEY = {
    "cutter_click": "nut_cutter.platesCut",
    "cutter_feed": "nut_cutter.feedHits",
    "crusher_type": "char_crusher.charsCrushed",
    "crusher_mojibake": "char_crusher.mojibake",
    "clock_align": "clock.minuteAlignments",
    "clock_overwind": "clock.overwinds",
    "water_feed": "water.pellets",
    "water_dive": "water.dives",
    "pomo_trip": "pomodoro.tripsCompleted",
    "copy_pages": "clipboard.pagesPrinted",
    "copy_fax": "clipboard.faxesSent",
    "load_deviation": "load.deviations",
    "dino_jump": "dino.jumps",
    "screen_react": "screen_time.collects",
    "weather_catch": "weather.catches",
    "bar_stall": "loading_bar.stalls",
    "machine_spin": "warp_machine.pulls",
    "obol_catch": "warp.obolsCaught",
    "salve_cure": "warp_salve.cures",
    "chamber_merge": "chamber.merges",
}


def expected_table(board, params=None, hist=None, inp=None, watch_rates=None,
                   intensities=(0.5, 1.0, 2.0)) -> list[dict]:
    """
    「不改摆法，只看当前放置」时，各机制会以什么频率触发。

    频率来源优先级：采样器实测（watch_rates）> 输入假设（交互类）> 历史频率。
    返回每行的三档参与强度期望。
    """
    params = params or model.Params()
    inp = inp or Inputs()
    watch_rates = watch_rates or {}
    rows = []
    for m in MECHANICS:
        base = _rate_for(m, hist, inp)
        key = LOG_KEY.get(m.key)
        sampled = (watch_rates or {}).get(key) if key else None
        if sampled:
            base = float(sampled)
        row = {"key": m.key, "cn": m.cn, "widget": m.widget, "trigger": m.trigger,
               "trigger_cn": TRIGGER_CN[m.trigger], "unit": m.unit,
               "rate_hist": _rate_for(m, hist, inp), "rate_sampled": sampled,
               "rate": base}
        for lv in intensities:
            row[f"rate@{lv:g}"] = base * Participation(intensity=lv).scale(m.trigger)
        rows.append(row)
    rows.sort(key=lambda r: -r.get("rate@2", 0))
    return rows


def trigger_summary(rows: list[dict], intensity: float = 1.0) -> dict:
    """按触发类型汇总期望频率（每小时次数）"""
    out = {}
    for r in rows:
        t = r["trigger"]
        out[t] = out.get(t, 0.0) + float(r.get(f"rate@{intensity:g}", 0.0))
    out["total"] = sum(out.values())
    return out
