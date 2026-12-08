#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""存档里的历史数据：日线、长期统计、按组件收入

存档字段（实测 slot-1，944 KB）：
  historyDaily           1499 条采样：{timestamp, widgets, wps, wpsPassive, wpsActive}
  historyLongTerm        21 条日线：{date, avgWps, peakWps, totalEarned, itemsBought,
                                    activeMs, avgPassiveWps, avgActiveWps, avgWpsByWidget{组件:WpS}}
  statsIncome            {passive, active, globalInput, byWidget{组件:{mantissa,exponent}}, warp, grey}
  statsWidgetStats       每类组件的交互计数（platesCut / heatGauges / feedHits / longestStreak …）
  statsLifetimeWidgetStats  同上，生涯累计
  statsSpending / statsSlotTenure / coupons / achievements / notes / verbLog …

注意：这些数字**不是**逐帧产出，而是按天/累计的统计，量级会受转生(ascension)影响，
例如 12-05 那天的 avgWps 是 2.46e74、12-06 是 1.03e22，跨度极大——用的时候要挑来源。
"""
from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass, field

from . import save


def num(v) -> float:
    """{mantissa, exponent} → float；普通数字原样返回"""
    if isinstance(v, dict) and "mantissa" in v:
        try:
            return float(v["mantissa"]) * 10.0 ** float(v.get("exponent") or 0)
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


@dataclass
class DayStat:
    date: str
    avg_wps: float = 0.0
    peak_wps: float = 0.0
    total_earned: float = 0.0
    active_ms: float = 0.0
    avg_passive: float = 0.0
    avg_active: float = 0.0
    by_widget: dict = field(default_factory=dict)

    @property
    def hours(self) -> float:
        return self.active_ms / 3.6e6


@dataclass
class History:
    daily: list = field(default_factory=list)          # historyDaily
    long_term: list = field(default_factory=list)      # list[DayStat]
    income_by_widget: dict = field(default_factory=dict)
    income: dict = field(default_factory=dict)
    widget_stats: dict = field(default_factory=dict)
    lifetime_widget_stats: dict = field(default_factory=dict)
    spending: dict = field(default_factory=dict)
    slot_tenure: dict = field(default_factory=dict)

    # ---------------- 当前状态 ----------------
    def latest_wps(self) -> float:
        """最近一次采样的总 WpS（historyDaily 末尾；没有就用最近日线的 avgWps）"""
        for e in reversed(self.daily):
            v = num(e.get("wps"))
            if v > 0:
                return v
        if self.long_term:
            return self.long_term[-1].avg_wps
        return 0.0

    def latest_passive_active(self) -> tuple[float, float]:
        for e in reversed(self.daily):
            p, a = num(e.get("wpsPassive")), num(e.get("wpsActive"))
            if p > 0 or a > 0:
                return p, a
        return 0.0, 0.0

    # ---------------- 占比 ----------------
    def shares(self, source: str = "income", days: int = 1) -> dict:
        """
        按组件算产出占比：

          income  —— statsIncome.byWidget（累计收入，最稳，跨转生累加）
          daily   —— 最近 days 天 avgWpsByWidget 的平均（日内口径，受当天玩法影响）
          latest  —— 最近一天
        """
        if source == "income":
            raw = {k: num(v) for k, v in (self.income_by_widget or {}).items()}
        else:
            pick = self.long_term[-days:] if days > 0 else self.long_term[-1:]
            acc: dict[str, float] = {}
            for d in pick:
                for k, v in d.by_widget.items():
                    acc[k] = acc.get(k, 0.0) + num(v)
            raw = acc
        raw = {k: v for k, v in raw.items() if v > 0}
        tot = sum(raw.values())
        return {k: v / tot for k, v in raw.items()} if tot > 0 else {}

    def table(self, days: int = 7) -> list[list]:
        """给 CLI 用的二维表：日期 / avgWps / peak / active 小时 / totalEarned"""
        rows = []
        for d in self.long_term[-days:]:
            rows.append([d.date, d.avg_wps, d.peak_wps, d.hours, d.total_earned])
        return rows


def load(path: str | None = None) -> History:
    st = save.load_state(path)
    h = History()
    h.daily = list(st.get("historyDaily") or [])
    for e in st.get("historyLongTerm") or []:
        h.long_term.append(DayStat(
            date=str(e.get("date") or ""),
            avg_wps=num(e.get("avgWps")),
            peak_wps=num(e.get("peakWps")),
            total_earned=num(e.get("totalEarned")),
            active_ms=num(e.get("activeMs")),
            avg_passive=num(e.get("avgPassiveWps")),
            avg_active=num(e.get("avgActiveWps")),
            by_widget={k: num(v) for k, v in (e.get("avgWpsByWidget") or {}).items()},
        ))
    inc = st.get("statsIncome") or {}
    h.income = {k: num(v) for k, v in inc.items() if k != "byWidget"}
    h.income_by_widget = {k: num(v) for k, v in (inc.get("byWidget") or {}).items()}
    h.widget_stats = st.get("statsWidgetStats") or {}
    h.lifetime_widget_stats = st.get("statsLifetimeWidgetStats") or {}
    h.spending = st.get("statsSpending") or {}
    h.slot_tenure = st.get("statsSlotTenure") or {}
    return h


def to_json(h: History, days: int = 30) -> str:
    return json.dumps({
        "latest_wps": h.latest_wps(),
        "income": h.income,
        "income_by_widget": h.income_by_widget,
        "shares_income": h.shares("income"),
        "daily": [{"date": d.date, "avgWps": d.avg_wps, "peakWps": d.peak_wps,
                   "activeHours": d.hours, "totalEarned": d.total_earned,
                   "byWidget": d.by_widget} for d in h.long_term[-days:]],
        "samples": h.daily[-days:],
        "widget_stats": h.widget_stats,
        "lifetime_widget_stats": h.lifetime_widget_stats,
    }, ensure_ascii=False, indent=1)
