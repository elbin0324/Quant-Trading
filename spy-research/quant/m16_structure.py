"""ES-only structure observable at each still-open V15 initial contact."""

from math import ceil, floor, log2, sqrt

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m5_exits import TICK
from .m12_execution import _tape
from .m12_swing import _history

KEY = ("date", "s", "d")
INPUT = (
    *KEY,
    "stage",
    "visit_s",
    "visit",
    "origin_s",
    "pivot_s",
    "level",
    "atr",
    "current_atr",
    "excursion",
    "band",
)
MINUTES = (1, 5, 15)
FEATURES = (
    *(f"h_body_{m}m" for m in MINUTES),
    *(f"h_wick_{m}m" for m in MINUTES),
    "h_compression",
    "h_overlap",
    "h_range_5m",
    "h_history_coverage",
    "h_history_tests",
    "h_history_known",
    "h_history_balance",
    "h_history_last",
    "h_confluence",
    "h_room_ahead",
    "h_room_behind",
    "h_round_near",
)
LOOKBACK = 90 * 60
GRID = 25


def _candles(p, edges, d, a):
    """Trailing candles end at the observed visit. No calendar-bar completion."""
    body, wick, spans = [], [], []
    end = edges[0]
    for m in MINUTES:
        points = p[edges[m] : end + 1]
        o, c, lo, hi = points[0], points[-1], points.min(), points.max()
        spans.append(hi - lo)
        body.append(d * (c - o) / (a * sqrt(m)))
        lower, upper = min(o, c) - lo, hi - max(o, c)
        wick.append(d * (lower - upper) / max(TICK, hi - lo))

    # Include the common endpoint in both neighboring one-minute windows.
    overlap = 0.0
    newest = p[edges[1] : end + 1]
    prev_lo, prev_hi = newest.min(), newest.max()
    for k in range(1, 5):
        x = p[edges[k + 1] : edges[k] + 1]
        lo, hi = x.min(), x.max()
        union = max(hi, prev_hi) - min(lo, prev_lo)
        shared = min(hi, prev_hi) - max(lo, prev_lo)
        overlap += shared / union if union else 1.0
        prev_lo, prev_hi = lo, hi
    compression = log2((spans[2] + TICK) / (sqrt(3) * (spans[1] + TICK)))
    return (*body, *wick, compression, overlap / 4, spans[1] / (a * sqrt(5)))


def _tests(x, band, barrier):
    """Past oriented offsets only. A new attempt needs a fresh departure.

    Collapse marks strictly between the separation price and the near edge.
    Each transition from separated to touching starts one visit. A return to
    separation necessarily resolves that visit before a new one can start.
    """
    away = x <= -barrier
    keep = np.flatnonzero(away | (x >= -band))
    a = away[keep]
    tests = keep[1:][a[:-1] & ~a[1:]]
    hits = np.flatnonzero(abs(x) >= barrier)
    at = hits.searchsorted(tests)
    signs = np.sign(x[hits[at[at < len(hits)]]])
    if len(signs):
        return len(tests), len(signs), signs.mean(), signs[-1]
    return len(tests), 0, 0.0, 0.0


def _references(prior, mean, level, band, height, visit, d):
    """One vote per family. Grid room skips all prices inside the frozen band."""
    low, high = prior.min(), prior.max()
    near_grid = abs(level - GRID * round(level / GRID)) <= band
    count = sum(
        (
            min(abs(level - low), abs(level - high)) <= band,
            abs(level - mean) <= band,
            near_grid,
        )
    )
    below = GRID * (ceil(min(visit, level - band) / GRID) - 1)
    above = GRID * (floor(max(visit, level + band) / GRID) + 1)
    ahead = behind = 4.0
    for price in (low, high, mean, below, above):
        if abs(price - level) <= band:
            continue
        distance = d * (price - visit) / height
        if distance > 0:
            ahead = min(ahead, distance)
        elif distance < 0:
            behind = min(behind, -distance)
    return count, ahead, behind, int(near_grid)


def features(day, raw, visits):
    """Compute aligned measurements using V15 visit-time columns only.

    The previous window ends strictly before the first attack's origin.
    It evaluates an area defined by the current pivot, not previously issued
    trading signals. The current pivot's own retreat is never a prior test.
    """
    if visits.empty:
        return pd.DataFrame(index=visits.index, columns=FEATURES, dtype=float)
    if not visits.columns.is_unique or visits.duplicated(list(KEY)).any():
        raise ValueError("Ambiguous first visit")
    v = visits[list(INPUT)]
    if (
        not v.date.eq(day).all()
        or not v.stage.eq(1).all()
        or not v.d.isin([-1, 1]).all()
        or not v.visit_s.eq(v.s).all()
        or not np.isfinite(v[list(INPUT[1:])].to_numpy(float)).all()
    ):
        raise ValueError("Expected dated initial visits")
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5:
        raise ValueError("Expected the five-column ES session tape")
    t, p = _tape(raw[: raw[:, 0].searchsorted(v.s.max(), side="right")])
    clocks = v[["origin_s", "pivot_s", "s"]].to_numpy().T
    idx = t.searchsorted(clocks)
    if (
        (idx >= len(t)).any()
        or not np.array_equal(t[idx], clocks)
        or (np.diff(idx, axis=0) <= 0).any()
    ):
        raise ValueError("Missing or misordered visit clocks")
    origins, pivots, contacts = idx
    start, _, atr = _history(day, t, p)
    if (
        t[-1] >= 82800
        or (origins < start[contacts]).any()
        or (atr[origins] <= 0).any()
        or not np.array_equal(p[contacts], v.visit)
        or not np.array_equal(p[pivots], v.level)
        or not np.array_equal(atr[contacts], v.current_atr)
        or not np.array_equal(atr[pivots], v.atr)
        or not np.array_equal(v.band, TICK * np.ceil(0.5 * v.atr / TICK))
        or not np.array_equal(v.excursion, TICK * np.ceil(4 * np.maximum(COST / USD, v.atr) / TICK))
        or (v.d * (v.visit - v.level) < -v.band).any()
        or (abs(v.visit - v.level) >= v.excursion / 2).any()
    ):
        raise ValueError("Visit inconsistent with its uninterrupted ES history")

    # Use the latest mark at or before each elapsed-minute boundary.
    edges = t.searchsorted(t[contacts, None] - 60 * np.arange(16), side="right") - 1
    lags = t.searchsorted(t[origins, None] - 60 * np.arange(1, 21), side="right") - 1
    if (edges[:, -1] < start[contacts]).any() or (lags[:, -1] < start[origins]).any():
        raise ValueError("Insufficient uninterrupted warmup")
    left = np.maximum(start[origins], t.searchsorted(t[origins] - LOOKBACK))
    means = p[lags].mean(axis=1)
    rows = []
    for k, (d, level, h, band) in enumerate(
        v[["d", "level", "excursion", "band"]].itertuples(index=False, name=None)
    ):
        i, origin, a = contacts[k], origins[k], left[k]
        prior = p[a:origin]
        barrier = TICK * ceil(h / (2 * TICK))
        rows.append(
            (
                *_candles(p, edges[k], d, atr[i]),
                (t[origin] - t[a]) / LOOKBACK,
                *_tests(d * (prior - level), band, barrier),
                *_references(prior, means[k], level, band, h, p[i], d),
            )
        )
    values = np.clip(np.asarray(rows, dtype=float), -4, 4)
    if not np.isfinite(values).all():
        raise ValueError("Invalid ES structure measurements")
    return pd.DataFrame(values, index=v.index, columns=FEATURES)
