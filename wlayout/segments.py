#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把历史按「跳变」分段，再分段看 PPS 构成

存档里 `historyDaily` 是 1499 条采样（timestamp / widgets / wps / wpsPassive / wpsActive），
`historyLongTerm` 是日线（含 avgWps、avgWpsByWidget）。

历史里会出现数量级跳变（转生、章节点、大升级），**跨跳变求平均没有意义**，
所以这里先按 |Δlog10(wps)| 切段，再逐段统计：

  · 段内时长、采样数、起止 WpS、峰值、增长率
  · 段内 PPS 构成（被动 / 主动）
  · 若日线覆盖该段，给出每组件占比
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import history as hist_mod


@dataclass
class Segment:
    index: int
    start_ts: int
    end_ts: int
    samples: int = 0
    wps_start: float = 0.0
    wps_end: float = 0.0
    wps_avg: float = 0.0
    wps_peak: float = 0.0
    passive_avg: float = 0.0
    active_avg: float = 0.0
    dates: list = field(default_factory=list)
    shares: dict = field(default_factory=dict)

    @property
    def hours(self) -> float:
        return max(0.0, (self.end_ts - self.start_ts) / 3.6e6)

    @property
    def growth(self) -> float:
        if self.wps_start > 0 and self.wps_end > 0:
            return self.wps_end / self.wps_start
        return 0.0

    @property
    def active_share(self) -> float:
        tot = self.passive_avg + self.active_avg
        if tot <= 0:
            return 0.0
        return max(0.0, min(1.0, self.active_avg / tot))


def from_long_term(long_term: list) -> list[dict]:
    """把日线转成同构的采样序列（分段用日线比用原始采样稳得多）"""
    out = []
    for d in long_term or []:
        ts = 0
        try:
            import datetime as dt
            ts = int(dt.datetime.strptime(d.date, "%Y-%m-%d")
                     .replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
        except Exception:
            pass
        out.append({"timestamp": ts, "wps": d.avg_wps,
                    "wpsPassive": d.avg_passive, "wpsActive": d.avg_active})
    return out


def find_breaks(samples: list[dict], jump_decades: float = 1.0) -> list[int]:
    """返回跳变位置（新段的起始下标）。默认 1 个数量级算一次跳变。"""
    breaks = [0] if samples else []
    for i in range(1, len(samples)):
        a = float(samples[i - 1].get("wps") or 0)
        b = float(samples[i].get("wps") or 0)
        if a <= 0 or b <= 0:
            continue
        if abs(math.log10(b / a)) >= jump_decades:
            breaks.append(i)
    return breaks


def segment(samples: list[dict], long_term: list | None = None,
            jump_decades: float = 1.0) -> list[Segment]:
    if not samples:
        return []
    breaks = find_breaks(samples, jump_decades)
    out: list[Segment] = []
    for n, start in enumerate(breaks):
        end = breaks[n + 1] if n + 1 < len(breaks) else len(samples)
        chunk = samples[start:end]
        if not chunk:
            continue
        wps = [float(x.get("wps") or 0) for x in chunk if float(x.get("wps") or 0) > 0]
        pas = [float(x.get("wpsPassive") or 0) for x in chunk]
        act = [float(x.get("wpsActive") or 0) for x in chunk]
        stamps = [int(x.get("timestamp") or 0) for x in chunk]
        stamps = [t for t in stamps if t > 0]
        seg = Segment(
            index=n + 1,
            start_ts=stamps[0] if stamps else 0,
            end_ts=stamps[-1] if stamps else 0,
            samples=len(chunk),
            wps_start=wps[0] if wps else 0.0,
            wps_end=wps[-1] if wps else 0.0,
            wps_avg=sum(wps) / len(wps) if wps else 0.0,
            wps_peak=max(wps) if wps else 0.0,
            passive_avg=sum(pas) / len(pas) if pas else 0.0,
            active_avg=sum(act) / len(act) if act else 0.0,
        )
        # 日线覆盖：按时间落在该段内的日期取平均占比
        if long_term:
            t0, t1 = seg.start_ts, seg.end_ts
            pick = [d for d in long_term
                    if getattr(d, "date", "") and
                    _ts_in_range(d, t0, t1)]
            if pick:
                seg.dates = [d.date for d in pick]
                acc: dict[str, float] = {}
                for d in pick:
                    tot = sum(v for v in d.by_widget.values() if v > 0) or 1.0
                    for k, v in d.by_widget.items():
                        acc[k] = acc.get(k, 0.0) + v / tot
                seg.shares = {k: v / len(pick) for k, v in acc.items()}
        out.append(seg)
    return out


def _ts_in_range(day, t0: int, t1: int) -> bool:
    """日线只有日期，粗略判断：取当天 00:00 UTC 的时间戳"""
    import datetime as dt
    try:
        d = dt.datetime.strptime(day.date, "%Y-%m-%d")
    except Exception:
        return False
    ts = int(d.replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    return t0 - 86400_000 <= ts <= t1 + 86400_000


def to_dict(segs: list[Segment]) -> list[dict]:
    return [{
        "index": s.index,
        "start": s.start_ts, "end": s.end_ts, "hours": round(s.hours, 2),
        "samples": s.samples,
        "wps_start": s.wps_start, "wps_end": s.wps_end,
        "wps_avg": s.wps_avg, "wps_peak": s.wps_peak,
        "growth": s.growth, "active_share": s.active_share,
        "dates": s.dates, "shares": s.shares,
    } for s in segs]
