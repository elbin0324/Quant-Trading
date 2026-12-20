"""Calendar opportunities with ES reaction state frozen by the decision clock."""

from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_quality
from .m5_exits import end
from .m12_execution import _tape
from .m12_swing import _history

GRID = tuple(range(3600, 79201, 1800))
CASH = tuple(range(59400, 77401, 1800))
KEY = ("date", "s")
FEATURES = (
    "es_return",
    "es_lag",
    "es_impulse",
    "es_location",
    "es_pressure",
    "es_extension",
    "es_hold",
    "es_retest",
    "es_fail",
)
COLUMNS = (*KEY, "mark_s", "mark", "pts", "cash", *FEATURES)
EVIDENCE = (
    "s_45",
    "s_16",
    "s_15",
    "s_5",
    "s_1",
    "open_16",
    "open_15",
    "close_5",
    "close_1",
    "low_30",
    "high_30",
    "low_15",
    "high_15",
    "low_5",
    "high_5",
    "up",
    "down",
)
AUDIT = (*KEY, "status", "mark_s", "quality", *EVIDENCE)


def _state(p, i, j):
    """Assess the last five minutes against the edge chosen at minute −5."""
    a, b, c, k, m = j
    prior = p[a : c + 1]
    impulse = p[c : i + 1]
    response = p[k : i + 1]
    low, high = prior.min(), prior.max()
    bottom, top = impulse.min(), impulse.max()
    lo, hi = response.min(), response.max()
    signs = np.diff(response)
    up, down = np.count_nonzero(signs > 0), np.count_nonzero(signs < 0)
    span = top - bottom
    pts = min(20.0, max(4.0, span))
    extension = p[k] - min(high, max(low, p[k]))
    d = int(np.sign(extension))
    edge = high if d > 0 else low
    touch = lo <= edge if d > 0 else hi >= edge
    failed = d * (p[i] - edge) <= 0
    values = (
        (p[i] - p[c]) / pts,
        (p[m] - p[b]) / pts,
        (p[k] - p[c]) / pts,
        (2 * p[i] - top - bottom) / span if span else 0.0,
        (up - down) / max(1, up + down),
        extension / pts,
        d if not touch else 0,
        d if touch and not failed else 0,
        -d if failed else 0,
    )
    audit = (p[b], p[c], p[k], p[m], low, high, bottom, top, lo, hi, up, down)
    return pts, np.clip(values, -4, 4), audit


def build_day(day, raw, *, data=Path("data"), audit=None):
    """Return valid half-hour decisions. Optionally append one audit dict per slot.

    Raw is the five-column M2 tape or None for a missing file. The independent
    minute quality screen reads completed ES bars under data/m3bars if present.
    """
    status = (
        "roll"
        if m5_quality.roll_window(day)
        else "missing"
        if raw is None or not len(raw)
        else None
    )
    if status:
        if audit is not None:
            audit.extend(dict(date=day, s=s, status=status) for s in GRID)
        return pd.DataFrame(columns=COLUMNS)
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5 or raw[-1, 0] >= 82800:
        raise ValueError("Expected a five-column ES session tape")
    t, p = _tape(raw)
    start, _, atr = _history(day, t, p)
    grid = np.asarray(GRID)
    marks = t.searchsorted(grid, side="right") - 1
    offsets = grid[:, None] - 60 * np.array([45, 16, 15, 5, 1])
    bounds = t.searchsorted(offsets, side="right") - 1
    check = m5_quality.assess(day, raw, marks[marks >= 0], data=data)
    quality = iter(check.itertuples(index=False, name=None))
    rows = []
    for s, i, j in zip(GRID, marks, bounds, strict=True):
        record = dict(date=day, s=s)
        if i >= 0:
            ok, label = next(quality)
            record.update(mark_s=int(t[i]), quality=label)
        if end(day, s) - s < 1800:
            status = "runway"
        elif i < 0:
            status = "no_mark"
        elif s - t[i] > 6:
            status = "late"
        elif not ok:
            status = "quality"
        elif j[0] < start[i] or atr[i] <= 0:
            status = "history"
        else:
            status = "valid"
            pts, values, extra = _state(p, i, j)
            rows.append((day, s, t[i], p[i], pts, int(s in CASH), *values))
            record.update(zip(EVIDENCE, (*t[j], *extra), strict=True))
        if audit is not None:
            audit.append(dict(**record, status=status))
    return pd.DataFrame(rows, columns=COLUMNS)
