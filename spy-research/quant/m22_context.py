"""V22 directional ES features on the unchanged V21 contact clock."""

from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import TICK
from .m12_context import CLOSE, OPEN, _minutes
from .m12_execution import _tape
from .m12_swing import _history

KEY = ["date", "s"]
INPUT = [*KEY, "mark", "d", "level_d", "current_atr"]
WINDOWS = (30, 90)
ROLLING = ("ok", "drift", "efficiency", "location", "range", "relative_vol")
FEATURES = [
    "a_d",
    "a_level_d",
    *(f"a_{m}m_{metric}" for m in WINDOWS for metric in ROLLING),
    "a_value_ok",
    "a_value",
    "a_pressure",
    "a_pre_ok",
    "a_pre_upper",
    "a_pre_lower",
    "a_pre_drift",
    "a_cash",
    "a_cash_age",
    "a_cash_ok",
    "a_cash_drift",
    "a_cash_location",
]


def _location(price, lo, hi):
    return (2 * price - lo - hi) / np.maximum(TICK, hi - lo)


def _rolling(t, p, start, i, atr, m):
    """Minute-spaced directional changes and extremes on every observed mark."""
    edge = t.searchsorted(t[i, None] - 60 * np.arange(m + 1), side="right") - 1
    ok = edge[:, -1] >= start[i]
    x = np.zeros((len(i), len(ROLLING)))
    if not ok.any():
        return x
    anchors = edge[ok]
    point = p[anchors]
    changes = point[:, :-1] - point[:, 1:]
    drift = point[:, 0] - point[:, -1]
    unit = atr[ok] * np.sqrt(m)
    spans = [p[left : right + 1] for left, right in anchors[:, [-1, 0]]]
    lo = np.array([a.min() for a in spans])
    hi = np.array([a.max() for a in spans])
    rms = np.sqrt(np.mean(changes**2, axis=1))
    recent = np.sqrt(np.mean(changes[:, :5] ** 2, axis=1))
    x[ok] = np.column_stack(
        (
            np.ones(len(drift)),
            drift / unit,
            drift / np.maximum(TICK, np.abs(changes).sum(axis=1)),
            _location(point[:, 0], lo, hi),
            (hi - lo) / unit,
            np.log2(np.maximum(TICK, recent) / np.maximum(TICK, rms)),
        )
    )
    return x


def _value(t, p, start, i, atr, matched):
    """HLC3 activity-weighted price and candle pressure over thirty released minutes."""
    u = (t[i] - 2) // 60
    bars = matched[np.maximum(0, u[:, None] - np.arange(30))]
    o, high, low, close, volume = bars.transpose(2, 0, 1)
    ok = (t[start[i]] <= (u - 30) * 60) & (volume > 0).all(axis=1)
    weight = volume / np.maximum(1.0, volume.sum(axis=1, keepdims=True))
    value = (weight * ((high + low + close) / 3)).sum(axis=1)
    pressure = (weight * (close - o) / np.maximum(TICK, high - low)).sum(axis=1)
    return np.column_stack((ok, np.where(ok, (p[i] - value) / atr, 0), np.where(ok, pressure, 0)))


def _calendar(t, p, start, i, atr):
    """Eastern wall clock. No actual opening price is available before its first snapshot."""
    s = t[i]
    pre, opening = t.searchsorted([OPEN - 3600, OPEN])
    x = np.zeros((len(i), 9))
    if pre < opening and t[pre] - (OPEN - 3600) <= MAX_GAP and OPEN - t[opening - 1] <= MAX_GAP:
        released = (s >= OPEN + 2) & (start[i] <= pre)
        marks = p[pre:opening]
        unit = atr[released] * np.sqrt(60)
        x[released, 0] = 1
        x[released, 1] = (p[i[released]] - marks.max()) / unit
        x[released, 2] = (p[i[released]] - marks.min()) / unit
        x[released, 3] = (marks[-1] - marks[0]) / unit

    cash = (s >= OPEN) & (s < CLOSE)
    x[:, 4] = cash
    x[cash, 5] = (s[cash] - OPEN) / (CLOSE - OPEN)
    if opening < len(t) and t[opening] - OPEN <= MAX_GAP:
        known = cash & (i >= opening) & (start[i] <= opening)
        x[known, 6] = 1
        unit = atr[known] * np.sqrt(np.maximum(1, (s[known] - OPEN) / 60))
        x[known, 7] = (p[i[known]] - p[opening]) / unit
        for row in np.flatnonzero(known):
            marks = p[opening : i[row] + 1]
            x[row, 8] = _location(marks[-1], marks.min(), marks.max())
    return x


def extend(day, raw, events, data=Path("data")):
    """Return date, s and directional features only, in input order on one V21 session."""
    if not events.columns.is_unique or events.duplicated(KEY).any():
        raise ValueError("Expected unique V21 visit keys and columns")
    if events.empty:
        return pd.DataFrame(columns=KEY + FEATURES)
    rows = events[INPUT]
    if (
        not rows.date.eq(day).all()
        or not np.isfinite(rows[INPUT[1:]].to_numpy(float)).all()
        or not rows.s.between(0, 82799).all()
        or (rows.s % 1).any()
        or not rows[["d", "level_d"]].isin([-1, 1]).all().all()
    ):
        raise ValueError("Expected V21 visit clocks and signs on one session")
    t, p = _tape(np.asarray(raw))
    s = rows.s.to_numpy()
    i = t.searchsorted(s)
    if (
        (i >= len(t)).any()
        or not np.array_equal(t[i], s)
        or not np.array_equal(4 * p[i], rows.mark)
    ):
        raise ValueError("Visit clock or price absent from ES tape")
    t, p = t[: i.max() + 1], p[: i.max() + 1]
    start, _, a = _history(day, t, p)
    atr = a[i]
    if (atr <= 0).any() or not np.allclose(atr, rows.current_atr, atol=1e-10, rtol=0):
        raise ValueError("Incorrect as-of ES range")
    path = Path(data) / "m3bars" / (day + ".npy")
    bars = np.load(path, allow_pickle=False) if path.is_file() else None
    _, matched = _minutes(t, p, bars, False)
    values = np.column_stack(
        (
            rows[["d", "level_d"]].to_numpy(float),
            *(_rolling(t, p, start, i, atr, m) for m in WINDOWS),
            _value(t, p, start, i, atr, matched),
            _calendar(t, p, start, i, atr),
        )
    )
    if not np.isfinite(values).all():
        raise ValueError("Non-finite directional feature")
    result = rows[KEY].copy()
    result[FEATURES] = np.clip(values, -4, 4)
    return result
