#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
交互层：把「玩家输入」换算成产出（game.js 反查）

## 一、输入速度接口（源码常量）

| 接口 | 源码 | 含义 |
|---|---|---|
| `uk = {startPxPerMs:.3, capPxPerMs:2, capRatio:2, shape:1, cruiseMaxPxPerS:900}` | `thermal_slider` | 滑动速度 → 功率倍率 `iRt()`，0.3px/ms 以下无加成，2px/ms 到顶 ×2 |
| `fp(id, L, m) = maxFraction·L/(L+halfLevel)·1.1^(m-1)` | `bws` | 辐射协同速率：cutter .75/100、slider .12/60、crusher .275/40 |
| `pageCadenceMs`（servo 2000ms、furnace ×0.75） | `clipboard` | 复印节拍；`permanentPageMult = toner×2 × furnace×3` |
| `dino_jump_bounty`：跳一次 20 分，空中再按 80 分 | 升级描述 | 恐龙得分接口 |
| `machine_stake_ramp`：蓄力 +100% 赔付、jackpot ×30 | 升级描述 | 老虎机 |
| `load_duty_cycle`：平衡时 ×3 | 升级描述 | 负载 |

## 二、点击/打字单位（源码公式）

```js
sws(id, base, level, mark) = (base>0 ? base : kC[id]) × max(1,level) × 100^(mark-1)
aws(e, mark)               = e × 100 × 21600 × 2^(mark-1) × 1.25^max(0, mark-3)
Jle(id, base, mark)        = aws(sws(id, base, 100, mark), mark)
                             （nut_cutter 且 mark=1 时再 ×0.375）
```

`Jle` 是「一次切割/一次甩动」的产出单位；粉碎机走 `k_t()`
（`floor(accum×level) × heatPayoutMult × baseOutputMult` + 事件式协同）。

## 三、概率部分

| 机制 | 处理 |
|---|---|
| 老虎机 3 轮盘（Eye/Water/…）+ jackpot ×30 | 蒙特卡洛（轮盘符号分布见 `MACHINE_SYMBOLS`，含 `void_sieve`/`stake_ramp` 修正） |
| 幻境天气 6 次掷骰（`augur_forecast`） | 解析期望（`WEATHER_MIX`） |
| Obol 生成/拾取（`warpObolTimer` + 天气倍率） | 解析期望 + 可选蒙特卡洛验证 |
| 复印卡纸/CMYK 通道 | 用节拍 × 通道数做期望 |

> 说明：老虎机的符号权重在打包代码里被动画逻辑淹没，这里用「可配置的符号表 + 蒙特卡洛」
> 建模，参数集中在 `MACHINE_SYMBOLS`，可随时按实测替换。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import model

# ---------------------------------------------------------------- 源码常量
K9 = 100                 # 等级基准
WVT = 100                # Mark 底数（qO）
AWS_S = 21600            # aws 里的秒数因子（6 小时）
AWS_BASE = 2.0           # aws 的 2^(mark-1)
AWS_TAIL = 1.25          # aws 的 1.25^max(0, mark-3)
AWS_TAIL_FROM = 3
K_CUTTER_FIRST = 0.375   # nut_cutter 在 mark=1 时的 0.375

SLIDER = {"start_px_per_ms": 0.3, "cap_px_per_ms": 2.0,
          "cap_ratio": 2.0, "shape": 1.0, "cruise_max_px_per_s": 900.0}

RADIANT = {"nut_cutter": (0.75, 100), "thermal_slider": (0.12, 60), "char_crusher": (0.275, 40)}

CLIPBOARD = {"servo_ms": 2000, "base_cadence_ms": 6000, "furnace_cadence": 0.75,
             "toner_mult": 2, "furnace_page_mult": 3, "cmyk_channels": 4, "k_channels": 1}

DINO = {"jump_points": 20, "trick_points": 80, "second_chance": 1}

# 老虎机：符号权重（可替换成实测值）+ 赔付表
MACHINE_SYMBOLS = {"eye": 3, "water": 4, "shell": 5, "bolt": 6, "blank": 8}
MACHINE_PAYOUT = {"eye": 5.0, "water": 1.6, "shell": 1.2, "bolt": 0.9, "blank": 0.0}
MACHINE_JACKPOT_MULT = 30.0
MACHINE_OVERDRIVE = 1.0      # stake_ramp：最多 +100%
MACHINE_VOID_BONUS = 0.20    # 单个 Water 时 +20%


@dataclass
class Inputs:
    """玩家输入速度（每小时口径），全部可调"""
    clicks_per_hour: float = 1200.0          # 冲压点击
    keys_per_hour: float = 6000.0            # 键盘击键（粉碎机）
    slide_px_per_ms: float = 1.0             # 滑动速度
    slide_seconds_per_hour: float = 120.0    # 每小时真正在滑的时间
    spins_per_hour: float = 240.0            # 老虎机转动次数
    jumps_per_hour: float = 600.0            # 恐龙跳跃
    tricks_ratio: float = 0.5                # 空中特技占比
    obol_catch_ratio: float = 0.6            # 幻境符拾取成功率


# ---------------------------------------------------------------- 基础公式
def mark_mult(mark: int) -> float:
    return WVT ** (max(1, int(mark)) - 1)


def sws(kind: str, base: float, level: float, mark: int) -> float:
    from . import defs
    b = base if base and base > 0 else defs.KC_FALLBACK.get(kind, 0.0)
    return b * max(1.0, float(level)) * mark_mult(mark)


def aws(e: float, mark: int) -> float:
    m = max(1, int(mark))
    tail = max(0, m - AWS_TAIL_FROM)
    return max(0.0, e) * WVT * AWS_S * (AWS_BASE ** (m - 1)) * (AWS_TAIL ** tail)


def click_unit(kind: str, base: float, mark: int) -> float:
    """Jle：一次点击/甩动的产出单位"""
    v = aws(sws(kind, base, K9, mark), mark)
    if kind == "nut_cutter" and max(1, int(mark)) == 1:
        v *= K_CUTTER_FIRST
    return v


def radiant_rate(kind: str, level: float, mark: int) -> float:
    """fp()：辐射协同速率（只与等级/刻印有关）"""
    cfg = RADIANT.get(kind)
    if not cfg:
        return 0.0
    frac, half = cfg
    return frac * max(0.0, level) / (max(0.0, level) + half) * (1.1 ** (max(1, int(mark)) - 1))


def slider_power(px_per_ms: float) -> float:
    """iRt()：滑动速度 → 功率倍率（1 ~ 2）"""
    v = float(px_per_ms)
    if not math.isfinite(v) or v <= SLIDER["start_px_per_ms"]:
        return 1.0
    n = min(1.0, (v - SLIDER["start_px_per_ms"]) /
            (SLIDER["cap_px_per_ms"] - SLIDER["start_px_per_ms"]))
    return 1.0 + (SLIDER["cap_ratio"] - 1.0) * (n ** SLIDER["shape"])


def cruise_mult(cruise_px_per_s: float, fraction: float = 1.0) -> float:
    """ECs()：巡航速度相对 900px/s 的加成"""
    if cruise_px_per_s <= 0:
        return 1.0
    frac = max(0.0, min(1.0, fraction))
    return 1.0 + (max(1.0, SLIDER["cruise_max_px_per_s"] / cruise_px_per_s) - 1.0) * frac


# ---------------------------------------------------------------- 各组件的「每小时收入」
def cutter_per_hour(level: float, mark: int, inp: Inputs) -> float:
    """冲压：点击一次 = click_unit（Jle），前台任意位置点击都算"""
    return click_unit("nut_cutter", 0.0, mark) * inp.clicks_per_hour


def crusher_per_hour(level: float, mark: int, inp: Inputs,
                     accum_per_key: float = 1.0, heat_mult: float = 1.0,
                     base_mult: float = 1.0) -> float:
    """
    粉碎机：k_t() 的期望 —— 每次击键累积 accum，按 floor(accum×level) 结算
    近似为：每键产出 = accum_per_key × level × heat × baseOut，再乘事件式协同速率。
    """
    per_key = accum_per_key * max(0.0, level) * heat_mult * base_mult
    synergy = radiant_rate("char_crusher", level, mark) * per_key
    return (per_key + synergy) * inp.keys_per_hour


def slider_per_hour(level: float, mark: int, inp: Inputs) -> float:
    """滑杆：功率倍率 × 在滑时间内的基础产出"""
    base = click_unit("thermal_slider", 0.0, mark) / AWS_S      # 每秒
    powered = base * slider_power(inp.slide_px_per_ms)
    return powered * inp.slide_seconds_per_hour


def clipboard_pages_per_hour(upgrades: set[str] | None = None,
                             ink_channels: int | None = None) -> dict:
    """复印：节拍 → 每小时页数"""
    u = set(upgrades or ())
    cadence = CLIPBOARD["servo_ms"] if "copier_servo_motors" in u else CLIPBOARD["base_cadence_ms"]
    if "copier_copy_furnace" in u:
        cadence *= CLIPBOARD["furnace_cadence"]
    page_mult = (CLIPBOARD["toner_mult"] if "copier_toner" in u else 1) * \
                (CLIPBOARD["furnace_page_mult"] if "copier_copy_furnace" in u else 1)
    channels = ink_channels if ink_channels is not None else (
        CLIPBOARD["cmyk_channels"] if "copier_cmyk" in u else CLIPBOARD["k_channels"])
    pages = 3.6e6 / max(1.0, cadence)
    return {"cadence_ms": cadence, "pages_per_hour": pages,
            "page_mult": page_mult, "channels": channels,
            "effective_pages_per_hour": pages * page_mult * channels}


def dino_points_per_hour(inp: Inputs, level_mult: float = 1.0) -> dict:
    """恐龙：跳跃/特技 → 分数（被动产出按最高分缩放，单独由 model 处理）"""
    pts = inp.jumps_per_hour * (DINO["jump_points"] +
                                inp.tricks_ratio * DINO["trick_points"])
    return {"points_per_hour": pts * level_mult,
            "jumps": inp.jumps_per_hour, "tricks": inp.jumps_per_hour * inp.tricks_ratio}


# ---------------------------------------------------------------- 概率：老虎机
def machine_spin_once(rng: random.Random, overdrive: float = 0.0,
                      void_sieve: bool = False) -> float:
    """一次转动：三个轮盘独立抽取符号，三连按赔付表结算，三 Eye = jackpot"""
    syms = list(MACHINE_SYMBOLS)
    weights = [MACHINE_SYMBOLS[s] for s in syms]
    three = [rng.choices(syms, weights)[0] for _ in range(3)]
    if len(set(three)) == 1:
        sym = three[0]
        if sym == "eye":
            return MACHINE_JACKPOT_MULT * (1.0 + MACHINE_OVERDRIVE * overdrive)
        return MACHINE_PAYOUT[sym] * (1.0 + MACHINE_OVERDRIVE * overdrive)
    if void_sieve and three.count("water") == 1:
        return MACHINE_PAYOUT["water"] * MACHINE_VOID_BONUS
    return 0.0


def machine_ev_analytic(overdrive: float = 0.0, void_sieve: bool = False) -> float:
    """解析期望（三连概率 = Π 权重/总量）"""
    total = sum(MACHINE_SYMBOLS.values())
    ev = 0.0
    for sym, w in MACHINE_SYMBOLS.items():
        p3 = (w / total) ** 3
        pay = (MACHINE_JACKPOT_MULT if sym == "eye" else MACHINE_PAYOUT[sym])
        ev += p3 * pay * (1.0 + MACHINE_OVERDRIVE * overdrive)
    if void_sieve:
        # 恰好一个 water 且不构成三连：C(3,1)·p·(1-p)^2
        p = MACHINE_SYMBOLS["water"] / total
        ev += 3 * p * (1 - p) ** 2 * MACHINE_PAYOUT["water"] * MACHINE_VOID_BONUS
    return ev


def machine_ev_mc(trials: int = 200_000, seed: int = 7,
                  overdrive: float = 0.0, void_sieve: bool = False) -> dict:
    """蒙特卡洛：返回均值与标准误"""
    rng = random.Random(seed)
    s = 0.0
    s2 = 0.0
    for _ in range(trials):
        v = machine_spin_once(rng, overdrive, void_sieve)
        s += v
        s2 += v * v
    mean = s / trials
    var = max(0.0, s2 / trials - mean * mean)
    return {"mean": mean, "stderr": math.sqrt(var / trials), "trials": trials}


# ---------------------------------------------------------------- 能力解锁接口
# 升级 id → 它把哪个交互参数改成多少（game.js 里是硬编码分支，这里显式列出来）
UNLOCK_EFFECTS = {
    # 复印机
    "copier_servo_motors":   {"param": "clipboard.cadence_ms", "value": 2000,
                              "desc": "伺服电机：节拍 6s → 2s"},
    "copier_copy_furnace":   {"param": "clipboard.cadence_ms", "value": "*0.75",
                              "desc": "Copy Furnace：节拍 ×0.75、每页产出 ×3"},
    "copier_toner":          {"param": "clipboard.page_mult", "value": 2,
                              "desc": "碳粉：每页产出 ×2"},
    "copier_cmyk":           {"param": "clipboard.channels", "value": 4,
                              "desc": "CMYK：墨道 1 → 4"},
    "copier_homeopathic_ink": {"param": "clipboard.infinite_ink", "value": True,
                               "desc": "顺势墨水：相邻水族箱 → 无限墨"},
    # 老虎机
    "machine_stake_ramp":    {"param": "machine.overdrive", "value": 1.0,
                              "desc": "Obol Overdrive：蓄力最高 +100% 赔付"},
    "machine_void_sieve":    {"param": "machine.void_bonus", "value": 0.20,
                              "desc": "Void Sieve：单个 Water +20%"},
    "machine_quantum_echo":  {"param": "machine.insurance", "value": True,
                              "desc": "Occult Insurance：All-In 爆线返还"},
    # 恐龙
    "dino_jump_bounty":      {"param": "dino.trick_points", "value": 80,
                              "desc": "Jump Bounty：空中特技 +80 分"},
    "dino_second_chance":    {"param": "dino.extra_life", "value": 1,
                              "desc": "Spare Battery：每次跑多一条命"},
    # 负载
    "load_duty_cycle":       {"param": "load.balanced_mult", "value": 3.0,
                              "desc": "Duty Cycle：负荷平衡时 ×3"},
    # 滑杆
    "thermal_slider_cvt":    {"param": "slider.cap_ratio", "value": 2.0,
                              "desc": "CVT：滑动功率上限 ×2（SCs 读 slingshotCvt）"},
    "thermal_slider_global_mouse": {"param": "slider.tracks_background", "value": True,
                                    "desc": "Lossless Link：后台鼠标也全额计入速度"},
}


def unlock_effects(owned: set[str]) -> dict:
    """当前已解锁的交互参数（未解锁则用基础值）"""
    state = {
        "clipboard.cadence_ms": CLIPBOARD["base_cadence_ms"],
        "clipboard.page_mult": 1,
        "clipboard.channels": CLIPBOARD["k_channels"],
        "clipboard.infinite_ink": False,
        "machine.overdrive": 0.0,
        "machine.void_bonus": 0.0,
        "machine.insurance": False,
        "dino.trick_points": 0,
        "dino.extra_life": 0,
        "load.balanced_mult": 1.0,
        "slider.cap_ratio": SLIDER["cap_ratio"],
        "slider.tracks_background": False,
    }
    for uid in owned:
        eff = UNLOCK_EFFECTS.get(uid)
        if not eff:
            continue
        key, val = eff["param"], eff["value"]
        if isinstance(val, str) and val.startswith("*"):
            state[key] = state.get(key, 0) * float(val[1:])
        else:
            state[key] = val
    return state


def locked_unlocks(kind: str, owned: set[str]) -> list[dict]:
    """某组件还没解锁、且当前等级/刻印满足条件的交互升级（可以买）"""
    from . import defs
    d = defs.load().get(kind)
    if not d:
        return []
    return [{"id": s.id, "name": s.name, "effect": s.effect,
             "param": (UNLOCK_EFFECTS.get(s.id) or {}).get("param"),
             "desc": (UNLOCK_EFFECTS.get(s.id) or {}).get("desc", s.name)}
            for s in d.specials
            if s.id in UNLOCK_EFFECTS and s.id not in owned]


# ---------------------------------------------------------------- 实测：事件计数 → 单位收益
# 存档 statsWidgetStats / statsLifetimeWidgetStats 里的真实计数器
# 以毫秒为单位累计的计数器（需要换算成"分钟"再算频率）
MS_COUNTERS = {"listenedMs", "longestSessionMs", "overwindMs"}

EVENT_KEYS = {
    "nut_cutter":   ("platesCut",),
    "char_crusher": ("charsCrushed",),
    "clipboard":    ("pagesPrinted", "faxesSent"),
    "load":         ("deviations",),
    "dino":         ("jumps",),
    "water":        ("pellets",),
    "screen_time":  ("collects",),
    "weather":      ("catches",),
    "loading_bar":  ("loadsFinished",),
    "clock":        ("minuteAlignments",),
    "pomodoro":     ("tripsCompleted",),
    "warp_machine": ("pulls",),
    "warp_salve":   ("cures",),
    "jukebox":      ("listenedMs",),
}

WARP_SKY_PREFIX = "sky:"          # statsWidgetStats.warp["sky:veiled"] 等


def measured_units(hist, lifetime: bool = False) -> dict:
    """
    实测「每次事件收益」= statsIncome.byWidget / 该组件的事件计数。

    这是最硬的接口：不依赖我对公式的重构，直接来自存档。
    """
    stats = hist.lifetime_widget_stats if lifetime else hist.widget_stats
    rows = {}
    for kind, keys in EVENT_KEYS.items():
        counters = (stats or {}).get(kind) or {}
        events = 0.0
        used = None
        for k in keys:
            v = counters.get(k)
            if isinstance(v, (int, float)) and v > 0 and events == 0:
                events, used = float(v), k
        income = float((hist.income_by_widget or {}).get(kind, 0.0))
        rows[kind] = {
            "counter": used,
            "events": events,
            "income": income,
            "per_event": (income / events) if events > 0 else 0.0,
        }
    return rows


def measured_weather_mix(hist) -> dict:
    """
    实测幻境天气分布：statsWidgetStats.warp 的 sky:* 计数（比经验值 vzt 可靠）
    """
    warp = (hist.widget_stats or {}).get("warp") or {}
    raw = {k[len(WARP_SKY_PREFIX):]: float(v)
           for k, v in warp.items()
           if k.startswith(WARP_SKY_PREFIX) and isinstance(v, (int, float)) and v > 0}
    total = sum(raw.values())
    return {k: v / total for k, v in raw.items()} if total > 0 else {}


def measured_catch_rate(hist) -> float:
    """幻境符拾取率：obolsCaught / obolsGained"""
    warp = (hist.widget_stats or {}).get("warp") or {}
    gained = float(warp.get("obolsGained") or 0.0)
    caught = float(warp.get("obolsCaught") or 0.0)
    return (caught / gained) if gained > 0 else 0.0


# ---------------------------------------------------------------- 汇总
def active_hours(hist) -> float:
    """存档里的总活跃小时数（historyLongTerm.activeMs 累加）"""
    ms = sum(getattr(d, "active_ms", 0.0) or 0.0 for d in (hist.long_term or []))
    return ms / 3.6e6


def historic_rate(kind: str, hist, lifetime: bool = True) -> float:
    """历史事件频率（次/小时）= 生涯事件数 ÷ 总活跃小时"""
    stats = hist.lifetime_widget_stats if lifetime else hist.widget_stats
    hrs = active_hours(hist) or 0.0
    counters = (stats or {}).get(kind) or {}
    keys = EVENT_KEYS.get(kind) or ()
    for k in keys:
        v = counters.get(k)
        if isinstance(v, (int, float)) and v > 0:
            val = float(v) / 60000.0 if k in MS_COUNTERS else float(v)
            return (val / hrs) if hrs > 0 else 0.0
    return 0.0


def table(board, params: model.Params | None = None, inp: Inputs | None = None,
          units: dict | None = None, hist=None) -> list[dict]:
    """
    逐组件收入：**实测每次收益 × 事件频率**（两条都来自存档，口径自洽）。

    同时给出「假设输入速度」下的 what-if 值（cutter/crusher/slider/machine/dino），
    其余组件的事件频率来自历史，不受输入假设影响。
    """
    params = params or model.Params()
    inp = inp or Inputs()
    units = units or {}
    rows = []
    for w in board.placed():
        kind = w.kind
        u = units.get(kind) or {}
        per_event = float(u.get("per_event") or 0.0)
        base_rate = historic_rate(kind, hist) if hist is not None else 0.0

        assumed = None
        if kind == "nut_cutter":
            assumed, note = inp.clicks_per_hour, f"点击 {inp.clicks_per_hour:.0f}/h（背景可触发）"
        elif kind == "char_crusher":
            assumed, note = inp.keys_per_hour, f"击键 {inp.keys_per_hour:.0f}/h（背景可触发）"
        elif kind == "thermal_slider":
            power = slider_power(inp.slide_px_per_ms)
            assumed, note = base_rate, f"滑动功率 ×{power:.2f}（速度 {inp.slide_px_per_ms:.2f}px/ms）"
        elif kind == "warp_machine":
            assumed, note = inp.spins_per_hour, f"{inp.spins_per_hour:.0f} 转/h"
        elif kind == "dino":
            assumed, note = inp.jumps_per_hour, f"{inp.jumps_per_hour:.0f} 跳/h"
        else:
            note = "历史频率（事件 ÷ 活跃小时）"

        rows.append({
            "kind": kind,
            "per_event": per_event,
            "base_rate": base_rate,
            "value_per_hour": per_event * base_rate,          # 与存档口径自洽
            "whatif_rate": assumed,
            "whatif_value_per_hour": per_event * assumed if assumed is not None else None,
            "note": note,
            "radiant_rate": radiant_rate(kind, w.level, w.mark),
        })
    rows.sort(key=lambda r: -r["value_per_hour"])
    return rows
