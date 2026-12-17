"""Causal SPY level detection shared by the research run and local monitor.

Minutes count from 09:30 New York. Prices are dollars. Inputs are completed
minute bars only, including the most recently closed minute.
"""

from dataclasses import dataclass
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

O, H, L, C, V = range(5)  # noqa: E741
COLS = ["open", "high", "low", "close", "volume"]
EPS = 1e-8
NY = "America/New_York"


def clock(i):
    return f"{(570 + i) // 60:02d}:{(570 + i) % 60:02d}"


def full_sessions(start, end):
    cal = xc.get_calendar("XNYS", start="2008-01-01", end=max(str(end), "2027-12-31"))
    dates = cal.schedule.loc[str(start) : str(end)]
    return [
        str(d.date()) for d in dates.index[dates.close - dates.open == pd.Timedelta(minutes=390)]
    ]


def read_bars(path: Path, start="2009-01-01", end="2025-12-31", *, live=False):
    """Return a dictionary of uninterrupted session prefixes plus a quality audit.

    The historical file is unordered. Quarantine duplicate minutes instead of
    choosing one copy. A gap prevents new signals for the rest of that day.
    """
    frame = pd.read_csv(path, dtype={"timestamp": str, **dict.fromkeys(COLS, float)})
    if list(frame.columns) != ["timestamp", *COLS] or frame.empty:
        raise ValueError("Expected timestamp,open,high,low,close,volume and SPY prices in dollars")
    stamps = pd.to_datetime(frame.pop("timestamp"), format="%Y-%m-%d %H:%M:%S")
    if stamps.isna().any() or (stamps.dt.second != 0).any():
        raise ValueError("Invalid time. Use whole minute starts in New York time.")
    if live and (not stamps.is_monotonic_increasing or stamps.duplicated().any()):
        raise ValueError("The monitor requires increasing timestamps without duplicates")
    frame.index = pd.DatetimeIndex(stamps)
    frame = frame.between_time("09:30", "16:00", inclusive="left")
    if live:
        start = str(frame.index.min().date())
    dates = full_sessions(start, end)
    if not dates:
        raise ValueError("No regular sessions in requested period")
    frame = frame.loc[
        (frame.index >= pd.Timestamp(start))
        & (frame.index < pd.Timestamp(end) + pd.Timedelta(days=1))
    ]
    duplicates = frame.index.duplicated(keep=False)
    vals = frame.to_numpy()
    o, h, low, c, v = vals.T
    bad = (
        ~np.isfinite(vals).all(axis=1)
        | (low <= 0)
        | (v <= 0)
        | (v != np.floor(v))
        | (h < np.maximum(o, c))
        | (low > np.minimum(o, c))
    )
    if live and bad.any():
        raise ValueError("Invalid prices or share volume in the live recording")
    clean = frame.loc[~(duplicates | bad)]
    opens = pd.to_datetime(dates) + pd.Timedelta(hours=9, minutes=30)
    expected = (opens.to_numpy()[:, None] + np.arange(390) * np.timedelta64(1, "m")).ravel()
    cube = clean.reindex(expected).to_numpy(dtype=float).reshape(-1, 390, 5)
    sessions = {}
    incomplete = {}
    for day, bars in zip(dates, cube):
        gaps = np.flatnonzero(np.isnan(bars[:, O]))
        n = int(gaps[0]) if len(gaps) else 390
        if n != 390:
            incomplete[day] = n
        sessions[day] = bars[:n]
    return sessions, dict(
        duplicate_rows=int(duplicates.sum()),
        invalid_rows=int(bad.sum()),
        incomplete=incomplete,
        scheduled=len(sessions),
    )


@dataclass(frozen=True)
class Context:
    high: float
    low: float
    volumes: np.ndarray
    volatility: float


def context(history: list[np.ndarray]) -> Context | None:
    """Demand the preceding 20 scheduled full days, without substituting later bars."""
    prev = history[-20:]
    if len(prev) != 20 or any(len(p) != 390 for p in prev):
        return None
    bars = np.stack(prev)
    highs = bars[:, :, H].max(axis=1)
    lows = bars[:, :, L].min(axis=1)
    scale = (highs - lows) / bars[:, -1, C] * 10000
    return Context(float(highs[-1]), float(lows[-1]), bars[:, :, V], float(scale.mean()))


@dataclass
class Attempt:
    level: str
    side: int
    price: float
    trigger: float
    sweep: int
    extreme: float
    reclaim: bool = False
    push: int | None = None
    rank: float = 0.0
    retest: int | None = None
    state: str = "failed_reclaim"

    @property
    def high_volume(self):
        return self.push is not None and self.rank >= 0.75

    def signal(self, rule="full"):
        if rule == "breach":
            return self.sweep
        if rule == "reclaim":
            return self.sweep if self.reclaim else None
        if rule == "push":
            return self.push
        if rule == "volume":
            return self.push if self.high_volume else None
        if rule == "retest":
            return self.retest
        if rule == "full":
            return self.retest if self.high_volume else None
        raise ValueError(f"Unknown rule {rule}")


def trace(bars, ctx, level, side, low, high, start, end):
    """Evaluate the first attempt only. Mirror prices into the long direction."""
    adverse, favorable = (L, H) if side == 1 else (H, L)
    price = low if side == 1 else high
    eligible = bars[start : min(end, 376)]
    hits = np.flatnonzero((price - eligible[:, adverse]) * side >= 0.01 - EPS)
    if not hits.size:
        return None
    i = int(hits[0]) + start
    b = bars[i]
    a = Attempt(level, side, float(price), float(b[favorable]), i, float(b[adverse]))
    if b[H] >= high + 0.01 - EPS and b[L] <= low - 0.01 + EPS:
        a.state = "dual_breach"
        return a
    if side * (b[O] - price) < -EPS or side * (b[C] - price) <= EPS:
        return a
    a.reclaim = True
    a.state = "await_push"
    for j in range(i + 1, min(len(bars), i + 4)):
        b = bars[j]
        if side * (b[adverse] - a.extreme) < -EPS:
            a.state = "invalidated"
            return a
        if side * (b[C] - a.trigger) > EPS:
            if side * (b[C] - b[O]) <= EPS:
                a.state = "wrong_direction"
                return a
            a.push = j
            a.rank = float(np.mean(ctx.volumes[:, j] <= b[V]))
            break
    if a.push is None:
        if len(bars) > i + 3:
            a.state = "push_expired"
        return a
    # Continue after a weak-volume push for attribution only. The primary
    # cannot accept it, even if a later candle has unusually high volume.
    a.state = "await_retest"
    for j in range(a.push + 1, min(len(bars), a.push + 6)):
        b = bars[j]
        if side * (b[adverse] - a.extreme) < -EPS:
            a.state = "invalidated"
            return a
        if side * (b[adverse] - a.trigger) <= EPS:
            if min(side * (b[O] - a.trigger), side * (b[C] - a.trigger)) <= EPS:
                a.state = "failed_retest"
                return a
            a.retest = j
            a.state = "confirmed" if a.high_volume else "weak_volume"
            return a
    if len(bars) > a.push + 5:
        a.state = "retest_expired"
    return a


def attempts(bars, ctx, level="prior"):
    if ctx is None:
        return []
    if level == "prior":
        windows = [(ctx.low, ctx.high, 0, 390)]
    elif level in ("opening", "block"):
        windows = []
        for i in range(30, min(len(bars), 376), 30):
            prev = bars[i - 30 : i]
            windows.append(
                (prev[:, L].min(), prev[:, H].max(), i, 390 if level == "opening" else i + 30)
            )
            if level == "opening":
                break
    else:
        raise ValueError(f"Unknown family {level}")
    result = []
    for window in windows:
        for side in (1, -1):
            event = trace(bars, ctx, level, side, *window)
            if event is not None:
                result.append(event)
    return sorted(result, key=lambda e: e.sweep)


def decisions(events, rule="full", delay=1):
    """One position at a time, no new entry while waiting or exposed."""
    from itertools import groupby

    timed = [
        (event.signal(rule), event)
        for event in events
        if event.signal(rule) is not None and event.state != "dual_breach"
    ]
    free_at = 0
    for signal, group in groupby(sorted(timed, key=lambda v: v[0]), key=lambda v: v[0]):
        candidates = [event for _, event in group]
        if len(candidates) != 1 or signal + 1 < free_at:
            continue
        entry = signal + 1 + delay
        exit_at = entry + 3
        if exit_at >= 390:
            continue
        yield candidates[0], entry, exit_at
        free_at = exit_at
