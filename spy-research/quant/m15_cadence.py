"""Reobserve the same ES series at two cadences, then lock the coarse visits."""

import numpy as np
import pandas as pd

from . import m5_quality
from . import m15_learn as learn
from .m2_sim import MAX_GAP, USD
from .m5_exits import end
from .m12_execution import DELAYS, _tape
from .m12_swing import _history
from .m15_timing import PATH, VISIT, _prices, visits

PRICES = [
    f"{prefix}_{field}"
    for prefix in DELAYS
    for field in ("entry_s", "entry", "split_s", "split", "split_reason")
]
PANEL = [*VISIT, "trigger", "mark", "rule", *PRICES]
FORECAST = ["b", "p0", "p_hit", "hit_gross", "direct_gross", "hit_side", "direct_side"]


def locked_paths(day, raw, coarse):
    """Start a new watch at each fixed arrival with its original geometry and inputs."""
    if coarse.empty:
        return coarse[PANEL].copy()
    if not coarse.date.eq(day).all() or not coarse.stage.eq(1).all():
        raise ValueError("Only first visits from a single session can be locked")
    t, p = _tape(raw)
    start, _, _ = _history(day, t, p)
    idx = t.searchsorted(coarse.visit_s)
    if (
        (idx >= len(t)).any()
        or not np.array_equal(t[idx], coarse.visit_s)
        or not np.array_equal(p[idx], coarse.visit)
    ):
        raise ValueError("The locked mark must exist at exactly the same second and price")
    rows = []
    for k, row in zip(idx, coarse.itertuples(), strict=True):
        stop = start.searchsorted(start[k], side="right")
        hits = np.flatnonzero(abs(p[k:stop] - row.level) >= row.excursion / 2)
        j = k + hits[0] if len(hits) else None
        if j == k:
            raise ValueError("Already resolved on arrival")
        hit = (np.nan, np.nan, np.nan) if j is None else (t[j], p[j], np.sign(p[j] - row.level))
        # Only the raw crossing and early exit are used. No new order on confirmation.
        rows.append((*hit, *_prices(day, t, p, k, j, False)))
    names = ["trigger", "mark", "rule", *(f"{pre}_{k}" for pre in DELAYS for k in PATH)]
    paths = pd.DataFrame(rows, columns=names, index=coarse.index)
    return coarse[list(VISIT)].join(paths)[PANEL]


def _mes(rows, marks):
    out = rows.copy()
    for kind in ("entry", "split"):
        prices = rows[f"n_{kind}_s"].map(marks)
        out[f"mes_{kind}"] = prices.where(rows[f"n_{kind}"].notna())
    return out


def _available(day, raw, data):
    """2026 single-segment clock. Latest fresh mark has quality and ATR as of that mark."""
    if not day.startswith("2026-"):
        raise ValueError("Expected the 2026 pilot")
    axis = np.arange(end(day, 0) - 1845 + 1)
    if not len(raw):
        return np.zeros(len(axis), dtype=bool)
    t, p = _tape(raw)
    _, _, atr = _history(day, t, p)
    quality = m5_quality.assess(day, raw, np.arange(len(t)), seconds=True, data=data)
    i = t.searchsorted(axis, side="right") - 1
    return (i >= 0) & (axis - t[i] <= MAX_GAP) & quality.ok.to_numpy()[i] & (atr[i] > 0)


def observe(day, raw, mes, *, data):
    """Use actual marks only. Both streams carry end-of-interval timestamps."""
    t, _ = _tape(raw)
    mes = np.asarray(mes, dtype=float)
    if mes.shape != t.shape or not len(t):
        raise ValueError("Expected a nonempty ES tape aligned with MES or missing values")
    present = ~np.isnan(mes)
    prices = mes[present]
    if not np.isfinite(prices).all() or (prices <= 0).any() or (prices % 0.25).any():
        raise ValueError("Expected positive MES tick prices or missing values")
    marks = pd.Series(mes, index=t)
    parts, counts, available = {}, dict(mes_seconds=int(present.sum())), {}
    for arm, stream in (("one", raw), ("three", raw[t % 3 == 0])):
        available[arm] = _available(day, stream, data)
        events = visits(day, stream, data=data, seconds=True)
        rows = learn.initial_visits(events) if len(events) else events
        parts[arm] = rows[PANEL]
        first = int(events.stage.eq(1).sum())
        counts[arm] = dict(
            marks=len(stream),
            available=int(available[arm].sum()),
            gaps=int((np.diff(stream[:, 0]) > MAX_GAP).sum()),
            visits=first,
            instant=first - len(rows),
            eligible=len(rows),
        )
    counts["common_seconds"] = int((available["one"] & available["three"]).sum())
    parts["locked"] = locked_paths(day, raw, parts["three"])
    frames = [_mes(rows, marks).assign(arm=arm) for arm, rows in parts.items() if len(rows)]
    return (pd.concat(frames, ignore_index=True) if frames else None), counts


def score(rows, fit):
    """Apply V15's published prior-years fit directly. No outcomes enter the design."""
    cutoff = np.datetime64("2026-01-01")
    if fit["year"] != 2026 or np.datetime64(fit["latest"]) >= cutoff or fit["terms"] != learn.TERMS:
        raise ValueError("Expected the original 2026 fit through 2025")
    _, live, b, p0 = learn._design(rows[learn.INPUT], cutoff, np.datetime64("2027-01-01"))
    direct = live @ np.asarray(fit["coef"]["direct"])
    probability = learn._fraction(p0, live @ np.asarray(fit["coef"]["hit"]))
    hit = 2 * USD * b * (probability - p0)
    return rows.assign(
        b=b,
        p0=p0,
        p_hit=probability,
        hit_gross=hit,
        direct_gross=direct,
        hit_side=learn.decision(rows.d, hit),
        direct_side=learn.decision(rows.d, direct),
    ).join(learn.outcomes(rows))


def scored(panel, fit):
    if set(panel.arm) != {"one", "three", "locked"}:
        raise ValueError("Expected all three observation rules")
    parts = {
        arm: score(rows.sort_values(learn.ID, ignore_index=True), fit)
        for arm, rows in panel.groupby("arm", sort=False)
    }
    same = [*VISIT, *FORECAST]
    pd.testing.assert_frame_equal(
        parts["three"][same], parts["locked"][same], check_exact=True, check_dtype=False
    )
    return pd.concat(parts.values(), ignore_index=True)
