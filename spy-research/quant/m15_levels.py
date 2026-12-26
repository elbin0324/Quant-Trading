"""Run the V13 reaction detector at and on both sides of every confirmed pivot."""

from collections import Counter
from math import ceil

import numpy as np
import pandas as pd

from . import m13_execution, m13_signal
from .m2_sim import COST, USD
from .m5_exits import TICK
from .m12_execution import DELAYS, _tape
from .m12_swing import _history

ARMS = ("near", "real", "far")
KEY = ["date", "d", "pivot_s"]
PIVOT = ["date", "d", "origin_s", "pivot_s", "confirmed_s", "pivot", "atr", "band", "excursion"]
EVENT = [
    *PIVOT,
    "arm",
    "level",
    "s",
    "visit_s",
    "visit_mark",
    "base_trigger",
    "trigger",
    "mark",
    "current_atr",
    "kind",
    "stage",
    "rule",
    "null_prob",
]
PATH = [
    "pts",
    *(
        f"{prefix}_{field}"
        for prefix in DELAYS
        for field in (
            "entry_s",
            "entry",
            *(f"{side}_{name}" for side in ("long", "short") for name in m13_execution.OUTCOMES),
        )
    ),
]


def _watches(p, start, atr):
    """Keep all natural pivots, even ones without any return in any arm.

    The reversal logic mirrors m13_signal._contacts. Each pivot independently
    arms three boundaries, ordered from nearest the retreat to furthest away.
    A first contact consumes only its own watch. A new pivot on the same side
    replaces only still untouched watches. No forward conditions on a visit.
    """
    heights = (TICK * np.ceil(4 * np.maximum(COST / USD, atr) / TICK)).tolist()
    radii = (TICK * np.ceil(0.5 * atr / TICK)).tolist()
    prices, segments = p.tolist(), start.tolist()
    change = np.r_[True, (np.diff(p) != 0) | (atr[:-1] == 0)]
    pivots, contacts, pending = [], [], {}
    segment = -1
    for i in np.flatnonzero((atr > 0) & change).tolist():
        if segments[i] != segment:
            pending.clear()
            segment = segments[i]
            high = low = i
            trend = 0
            continue

        price = prices[i]
        d = 1 if price > prices[i - 1] else -1
        if d in pending:
            idx, levels, band = pending[d]
            # A single observed jump can cross two or all three near edges.
            while levels and d * (price - levels[0][1]) >= -band:
                arm, level = levels.pop(0)
                contacts.append((i, idx, arm, level))
            if not levels:
                del pending[d]

        if trend == 0:
            if price > prices[high]:
                high = i
            if price < prices[low]:
                low = i
            if price - prices[low] >= heights[low]:
                trend, origin, extreme = 1, low, i
            elif prices[high] - price >= heights[high]:
                trend, origin, extreme = -1, high, i
            continue

        retreat = trend * (prices[extreme] - price)
        if retreat < 0:
            extreme = i
        elif retreat >= heights[extreme]:
            h, band = heights[extreme], radii[extreme]
            shift = TICK * (3 * int(h / TICK) // 4)
            if not h / 2 + band < shift < h - band:
                raise ValueError("Control overlaps true band or opened inside its own band")
            levels = [
                (arm, prices[extreme] + sign * trend * shift)
                for arm, sign in zip(ARMS, (-1, 0, 1), strict=True)
            ]
            pending[trend] = len(pivots), levels, band
            pivots.append((trend, origin, extreme, i, band, h))
            trend, origin, extreme = -trend, extreme, i
    return pivots, contacts


def events(day, raw):
    """Return natural pivots, eligible decisions before quality, and watch counts."""
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5 or (len(raw) and raw[-1, 0] >= 82800):
        raise ValueError("Expected session seconds, ES, NQ, RTY and VIX")
    audit = {arm: Counter() for arm in ARMS}
    if not len(raw):
        return pd.DataFrame(columns=PIVOT), pd.DataFrame(columns=EVENT), audit
    t, p = _tape(raw)
    start, _, atr = _history(day, t, p)
    pivots, visits = _watches(p, start, atr)
    parents = [(day, d, t[o], t[k], t[c], p[k], atr[k], b, h) for d, o, k, c, b, h in pivots]
    rows = []
    for i, idx, arm, level in visits:
        d, _, _, _, band, h = pivots[idx]
        stop = start.searchsorted(start[i], side="right")
        x = d * (p[i:stop] - level)
        # Prices move on the tick grid even when half the excursion falls between ticks.
        barrier = TICK * ceil(h / (2 * TICK))
        for first, visit, last, kind in m13_signal._resolve(day, t[i:stop], x, h, band, audit[arm]):
            j = i + last
            prob = min(1.0, max(0.0, 0.5 + x[visit] / (2 * barrier)))
            rows.append(
                (
                    *parents[idx],
                    arm,
                    level,
                    t[i],
                    t[i + visit],
                    p[i + visit],
                    t[i + first],
                    t[j],
                    p[j],
                    atr[j],
                    kind,
                    2 if visit else 1,
                    d if x[last] > 0 else -d,
                    prob,
                )
            )
    frame = pd.DataFrame(rows, columns=EVENT)
    frame.sort_values(["trigger", "s", "d", "stage", "arm"], inplace=True, ignore_index=True)
    return pd.DataFrame(parents, columns=PIVOT), frame, audit


def evaluate(day, raw):
    """Apply V13 quality on each episode prefix and price both protected sides."""
    pivots, rows, audit = events(day, raw)
    decisions = []
    for arm, group in rows.groupby("arm", sort=False):
        screened = m13_signal.screen(day, raw, group)
        for stage, label in ((1, "primary"), (2, "retest")):
            audit[arm][label + "_excluded"] = int(
                group.stage.eq(stage).sum() - screened.stage.eq(stage).sum()
            )
        if len(screened):
            decisions.append(screened)
    if not decisions:
        return pivots, pd.DataFrame(columns=[*EVENT, "quality", *PATH]), audit
    result = pd.concat(decisions, ignore_index=True).sort_values(
        ["trigger", "s", "d", "stage", "arm"], ignore_index=True
    )
    prices = m13_execution.paths(day, raw, result)[PATH]
    if not prices.index.equals(result.index):
        raise ValueError("Misaligned reaction paths")
    return pivots, pd.concat([result, prices], axis=1, verify_integrity=True), audit
