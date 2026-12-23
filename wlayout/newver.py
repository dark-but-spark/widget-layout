#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新版（Dec-2025 构建）游戏公式的 Python 翻译：产出 + 余响（Echoes）

说明：这里的每条公式都按新版 `game.js` 的口径翻译成 Python（不附反编译位置/符号）。
旧版 3.13.37 的模型在 `model.py`，保留兼容。

## 产出公式要点（新版）

* 所有自身有基础产出（baseProduction>0）的组件：
      final = base · level · 100^(mark-1) · 特殊升级乘积 · 全局乘数
  **Mark 每级 ×100**（连 dino 等也一样）。
* 交互三件套 `nut_cutter / thermal_slider / char_crusher` 的 baseProduction = 0；
  只有下面两种情形它们才有 `final`（才有资格给别人的协同供血）：
    - **滑杆在“全速前进”巡航中**（存档 customData.slingshotUntil > now）：
        cruise_base = 75 × {4 普通 / 9 two_stroke / 16 internal_combustion}
                      · thermal_slider 成就基础产出倍率
                      · min(2, slingshotCvt)      （需持有 thermal_slider_cvt）
        再乘 ae = min(50, 1 + 0.02·调谐等级) · (1 + 0.1·幻境回响等级)
    - **粉碎机在 dripstone 分支**（装有 char_crusher_dripstone）：
        dripstone_base = 0.4 · (被时钟“时间驱动” ? 2 : 1) · 10 · 2.8
        （10 是粉碎机的基准产出常量；结果 = 11.2 或 22.4）
* 协同接收：只有“巡航中且有 thermal_slider_synergy 的滑杆”和
  “dripstone 且有 char_crusher_synergy 的粉碎机”会收协同：
      rate = fp(kind, level, mark) · linkStrength · rate_scale
      final = 自身 + rate · Σ邻居 final（邻居若也在接收集合里用它的“自身”，无反馈）
  其中 rate_scale：滑杆 3(内燃) / 2(two_stroke) / 0.75(普通)；
  粉碎机 0.4（或 0.8 被时间驱动时）· timeDriveSpeedMult。
* fp(kind, level, mark) = maxFraction · level/(level+halfLevel) · 1.1^(mark-1)
    nut_cutter .75/100, thermal_slider .12/60, char_crusher .275/40, dino .06/40
* linkStrength = 1 + 0.05·⌊协同教义等级/3⌋；≥198 时相邻判定含斜向。
* 冲压机每次切割的协同：
      floor( (Σ邻居 final) · linkStrength · fp("nut_cutter", level, mark) )

## 余响（Echoes，券投入灰域）

    券 → 余响：
        35                                   siteId == "splice"（Piecework 券）
        echo_base(pct) · (premium ? 1.5 : 1)  其他券（forItem / promo 不可投 → 0）
    echo_base(pct):
        1500                                               pct >= 100
        round(100·ln(1−pct/100)/ln(0.6))                   pct > 40
        分段线性 [[1,8],[5,18],[10,30],[15,42],[25,65],[40,100]]   pct <= 40
    另外：scrap 5、warpCoin(obol) 8；灰域抽一次 60（一次最多 10 连）。
    普通合券（同类型两张 → 一张）：
        n=max(a,b), m=min(a,b)·(100−n)/100
        新 pct = min(99, ⌈n+m⌉−1, max(n+1, round_half_up(n+m/2)))，必须 >n
    Piecework 融合：目标 99 → 100%；否则 目标 + 均匀随机 3..12（封顶 99）。
"""
from __future__ import annotations

import math
import time

from . import defs, model
from .save import Board, Placed

# ---------------------------------------------------------------- 常量
BASE_COEF = {"nut_cutter": 1, "thermal_slider": 75, "char_crusher": 10}
FP_TABLE = {                                        # (maxFraction, halfLevel)
    "nut_cutter": (0.75, 100),
    "thermal_slider": (0.12, 60),
    "char_crusher": (0.275, 40),
    "dino": (0.06, 40),
}
ATTUNEMENT_HARD_CAP = 50.0
ATTUNEMENT_PER_LEVEL = 0.02
WARP_ECHO_PER_LEVEL = 0.1

SLIDER_CRUISE_COEF = {"vanilla": 4, "twostroke": 9, "rotary": 16}     # × 75
SLIDER_RATE_SCALE = {"vanilla": 0.75, "twostroke": 2.0, "rotary": 3.0}
SLIDER_CVT_CAP = 2.0

CRUSHER_DRIP_COEF = 0.4
CRUSHER_DRIP_BASE = 10.0                           # 粉碎机基准产出常量
CRUSHER_DRIP_Z = 2.8
CRUSHER_DRIVEN_MULT = 2.0                          # 被时钟“时间驱动”时

SP_SLIDER_ROTARY = "thermal_slider_internal_combustion"
SP_SLIDER_TWO = "thermal_slider_two_stroke"
SP_SLIDER_CVT = "thermal_slider_cvt"
SP_SLIDER_SYN = "thermal_slider_synergy"
SP_CRUSH_DRIP = "char_crusher_dripstone"
SP_CRUSH_DOWN = "char_crusher_downpour"
SP_CRUSH_SYN = "char_crusher_synergy"
SP_CLOCK_DRIVE = "clock_time_drive"
TIME_DRIVE_TARGETS = ("char_crusher", "thermal_slider", "nut_cutter")


# ---------------------------------------------------------------- 基础函数
def jsround(x: float) -> int:
    """四舍五入（.5 向上；Python 内置是银行家舍入）"""
    return int(math.floor(x + 0.5))


def mark_mult(mark: int) -> float:
    """100^(mark-1)"""
    return 100.0 ** (max(1, int(mark)) - 1)


# 兼容旧调用名
TL = mark_mult


def fp(kind: str, level: float, mark: int) -> float:
    """协同系数：maxFraction · level/(level+halfLevel) · 1.1^(mark-1)"""
    r = FP_TABLE.get(kind)
    if not r or level <= 0:
        return 0.0
    mx, half = r
    return mx * level / (level + half) * (1.1 ** (max(1, int(mark)) - 1))


Q_ = fp


def link_strength(synergy_level: int) -> float:
    """1 + 0.05·⌊等级/3⌋"""
    return 1.0 + 0.05 * (int(synergy_level) // 3)


def attunement_mult(attunement_level: int) -> float:
    """min(50, 1 + 0.02·等级)"""
    return min(ATTUNEMENT_HARD_CAP,
               1.0 + ATTUNEMENT_PER_LEVEL * max(0.0, float(attunement_level)))


def warp_echo_mult(level: int) -> float:
    return 1.0 + WARP_ECHO_PER_LEVEL * max(0, int(level))


def slider_variant(specials) -> str:
    s = set(specials or ())
    if SP_SLIDER_TWO in s:
        return "twostroke"
    if SP_SLIDER_ROTARY in s:
        return "rotary"
    return "vanilla"


def slider_cruise_base(specials) -> float:
    """滑杆巡航的“基准产出”（未乘成就倍率/全局倍率）"""
    return float(BASE_COEF["thermal_slider"] * SLIDER_CRUISE_COEF[slider_variant(specials)])


def slider_cvt_scale(specials, slingshot_cvt: float | None) -> float:
    """持 thermal_slider_cvt 时：min(2, slingshotCvt)，否则 1"""
    if SP_SLIDER_CVT not in set(specials or ()) or not slingshot_cvt:
        return 1.0
    try:
        v = float(slingshot_cvt)
    except (TypeError, ValueError):
        return 1.0
    return min(SLIDER_CVT_CAP, v) if v > 1 else 1.0


def slider_rate_scale(specials) -> float:
    return SLIDER_RATE_SCALE[slider_variant(specials)]


def crusher_variant(specials) -> str:
    s = set(specials or ())
    if SP_CRUSH_DRIP in s:
        return "dripstone"
    if SP_CRUSH_DOWN in s:
        return "downpour"
    return "standard"


def crusher_dripstone_base(time_driven: bool) -> float:
    """dripstone 粉碎机的基准产出：0.4·(driven?2:1)·10·2.8 = 11.2 / 22.4"""
    return (CRUSHER_DRIP_COEF * (CRUSHER_DRIVEN_MULT if time_driven else 1.0)
            * CRUSHER_DRIP_BASE * CRUSHER_DRIP_Z)


def crusher_dripstone_rate(time_driven: bool) -> float:
    """dripstone 粉碎机收协同时的倍率：0.4 / 0.8"""
    return CRUSHER_DRIP_COEF * (CRUSHER_DRIVEN_MULT if time_driven else 1.0)


# 旧名字兼容
iVe = slider_cruise_base
Fpo = slider_cvt_scale
Ggo = slider_rate_scale
bSo = crusher_dripstone_base
ySo = crusher_dripstone_rate


# ---------------------------------------------------------------- 产出求解
def _doctrine_levels(state: dict) -> dict:
    up = state.get("upgrades") or {}
    return up.get("doctrineLevels") or {}


def _level(doc: dict, name: str) -> int:
    v = doc.get(name) or {}
    try:
        return int(v.get("level") or 0)
    except (TypeError, ValueError):
        return 0


def _salvage_levels(state: dict) -> dict:
    asc = state.get("ascension") or {}
    out = {}
    for r in asc.get("recoveries") or []:
        out[r] = max(1, out.get(r, 1))
    for k, v in (asc.get("salvageLevels") or {}).items():
        try:
            out[k] = max(out.get(k, 0), int(v))
        except (TypeError, ValueError):
            pass
    return out


def _raw_widgets(state: dict) -> dict:
    return {w.get("instanceId"): w for w in (state.get("placedWidgets") or [])}


def is_cruising(raw_widget: dict | None, now_ms: float | None = None) -> bool:
    if not raw_widget:
        return False
    cd = raw_widget.get("customData") or {}
    until = cd.get("slingshotUntil")
    if not isinstance(until, (int, float)):
        return False
    now = time.time() * 1000 if now_ms is None else now_ms
    return until > now


def is_time_driven(board: Board, w: Placed, diagonal: bool) -> bool:
    """相邻有带 clock_time_drive 的时钟（内燃滑杆不吃时间驱动）"""
    if w.kind not in TIME_DRIVE_TARGETS:
        return False
    if w.kind == "thermal_slider" and SP_SLIDER_ROTARY in w.specials:
        return False
    for o in model.neighbors(board, w, diagonal):
        if o.kind == "clock" and SP_CLOCK_DRIVE in o.specials:
            return True
    return False


def static_own(w: Placed, d_mult: float, workshop_mult: float) -> float:
    d = defs.load().get(w.kind)
    base = float(d.base_production if d else 0.0)
    if base <= 0:
        return 0.0
    return base * max(1, int(w.level)) * mark_mult(w.mark) * model.specials_mult(w) * d_mult * workshop_mult


def solve(board: Board, state: dict, now_ms: float | None = None, scale: float = 1.0) -> dict:
    """新版产出：返回 {"total", "details": {iid: {kind, own, rate, bonus, final, neighbors}}}（相对量级）。"""
    doc = _doctrine_levels(state)
    ws_level = _level(doc, "workshop")
    syn_level = _level(doc, "synergy")
    att_level = _level(doc, "attunement")
    LS = link_strength(syn_level)
    diagonal = syn_level >= model.DIAGONAL_MIN_LEVEL
    salv = _salvage_levels(state)
    skilled = 1.1 ** int(salv.get("skilled_hands", 0) or 0)
    warp_echo = warp_echo_mult(int(salv.get("warp_echo", 0) or 0))
    c_att = attunement_mult(att_level)
    workshop_mult = model.doctrine_workshop_output(ws_level)

    raw = _raw_widgets(state)
    placed = board.placed()
    by_iid = {w.iid: w for w in placed}

    det: dict[str, dict] = {}
    receiving: dict[str, dict] = {}
    for w in placed:
        raw_w = raw.get(w.iid)
        d_common = workshop_mult * skilled * scale
        own = 0.0
        kind = w.kind
        if kind == "thermal_slider":
            cruising = is_cruising(raw_w, now_ms)
            if cruising:
                cvt = ((raw_w or {}).get("customData") or {}).get("slingshotCvt")
                base = slider_cruise_base(w.specials) * slider_cvt_scale(w.specials, cvt)
                ae = c_att * warp_echo
                own = (base * ae * max(1, int(w.level)) * mark_mult(w.mark)
                       * model.specials_mult(w) * d_common)
                if SP_SLIDER_SYN in w.specials:
                    receiving[w.iid] = {"rate": fp("thermal_slider", w.level, w.mark) * LS
                                        * slider_rate_scale(w.specials)}
        elif kind == "char_crusher":
            driven = is_time_driven(board, w, diagonal)
            if crusher_variant(w.specials) == "dripstone":
                base = crusher_dripstone_base(driven)
                own = (base * max(1, int(w.level)) * mark_mult(w.mark)
                       * model.specials_mult(w) * d_common)
                if SP_CRUSH_SYN in w.specials:
                    receiving[w.iid] = {"rate": fp("char_crusher", w.level, w.mark) * LS
                                        * crusher_dripstone_rate(driven)}
        else:
            own = static_own(w, d_common, 1.0)
        det[w.iid] = {"kind": kind, "own": own, "final": own, "rate": 0.0, "bonus": 0.0,
                      "neighbors": [o.kind for o in model.neighbors(board, w, diagonal)]}

    for iid, r in receiving.items():
        w = by_iid[iid]
        rate = r["rate"]
        s = 0.0
        for o in model.neighbors(board, w, diagonal):
            s += det[o.iid]["own"] if o.iid in receiving else det[o.iid]["final"]
        bonus = rate * s
        det[iid]["rate"] = rate
        det[iid]["bonus"] = bonus
        det[iid]["final"] = det[iid]["own"] + bonus

    total = sum(d["final"] for d in det.values())
    return {"total": total, "details": det, "link_strength": LS,
            "diagonal": diagonal, "attunement_mult": c_att}


def cut_synergy(board: Board, state: dict, now_ms: float | None = None) -> dict:
    """冲压机每次切割的协同：floor((Σ邻居 final)·linkStrength·fp(nut_cutter,lv,mk))"""
    sol = solve(board, state, now_ms)
    det = sol["details"]
    out = {}
    for w in board.placed():
        if w.kind != "nut_cutter":
            continue
        nb = model.neighbors(board, w, sol["diagonal"])
        parts = [(o.kind, det[o.iid]["final"]) for o in nb]
        s = sum(v for _, v in parts)
        rl = s * sol["link_strength"]
        bonus = math.floor(rl * fp("nut_cutter", w.level, w.mark))
        out[w.iid] = {"per_cut_bonus": bonus, "parts": parts, "sum": s,
                      "share": {k: (v / s if s else 0.0) for k, v in parts}}
    return out


# ---------------------------------------------------------------- 余响（Echoes）
ECHO_SLICE_FLAT = 35
ECHO_PREMIUM_MULT = 1.5
ECHO_PCT_100 = 1500
ECHO_SCRAP = 5
ECHO_OBOL = 8
ECHO_DRAW_COST = 60
ECHO_MAX_DRAWS = 10
ECHO_CURVE = [(1, 8), (5, 18), (10, 30), (15, 42), (25, 65), (40, 100)]
_ECHO_LOG_DEN = math.log(1 - 40 / 100.0)
PIECEWORK_SITE = "splice"


def echo_base(pct: float) -> int:
    """券百分比 → 基础余响"""
    p = float(pct)
    if p >= 100:
        return ECHO_PCT_100
    if p > 40:
        n = min(99.0, p)
        return jsround(100 * (math.log(1 - n / 100.0) / _ECHO_LOG_DEN))
    t = ECHO_CURVE
    if p <= t[0][0]:
        return t[0][1]
    for i in range(1, len(t)):
        s, o = t[i]
        if p > s:
            continue
        a, r = t[i - 1]
        if p == s:
            return o
        return jsround(r + (o - r) * ((p - a) / (s - a)))
    return t[-1][1]


NXo = echo_base


def coupon_echo(coupon: dict) -> int:
    """把一张券投入灰域能得到多少余响（不可投=0）"""
    if not isinstance(coupon, dict):
        return 0
    if coupon.get("forItem") or coupon.get("siteId") == "promo":
        return 0
    if coupon.get("siteId") == PIECEWORK_SITE:
        return ECHO_SLICE_FLAT
    t = echo_base(coupon.get("pct") or 0)
    return jsround(t * ECHO_PREMIUM_MULT) if coupon.get("type") != "basic" else t


sNn = coupon_echo


def merge_pct(a: float, b: float) -> int | None:
    """普通合券（同类型两张 → 新百分比；必须大于 max 才可合）"""
    n = max(a, b)
    m = min(a, b) * (100 - n) / 100.0
    o = math.ceil(n + m - 1e-9) - 1
    i = min(99, o, max(n + 1, jsround(n + m / 2)))
    return i if i > n else None


czt = merge_pct


def boost_ev(pct: float, premium: bool = False) -> float:
    """一张 Piecework 喂给 pct 的期望余响（99→100 必成；否则 +3..12 均匀、封顶 99）"""
    def V(x: float) -> float:
        return jsround(echo_base(x) * ECHO_PREMIUM_MULT) if premium else echo_base(x)
    if pct >= 99:
        return V(100)
    return sum(V(min(99, pct + a)) for a in range(3, 13)) / 10.0


# 分水岭：Piecework 喂给该 pct 的期望增益 ≥ 35（= 直接投灰域）
PIECEWORK_THRESHOLD = {"basic": 54, "premium": 38}


def piecework_worth(pct: float, premium: bool = False) -> bool:
    v = echo_base(pct) * (ECHO_PREMIUM_MULT if premium else 1.0)
    gain = boost_ev(pct, premium) - jsround(v)
    return gain > ECHO_SLICE_FLAT
