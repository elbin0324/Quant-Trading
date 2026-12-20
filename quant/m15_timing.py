"""V13 visits before confirmation, plus matched ten-minute ES price paths."""

from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import m5_quality, m12_swing
from .m5_exits import eligible
from .m12_execution import DELAYS, _settle, _tape, _window
from .m13_signal import KEY, _attacks, _contacts

# Only fields in VISIT are available when placing an early order. For a retest
# the original attack measurements still end at s, not the fresh visit_s.
VISIT = (
    *KEY,
    "visit_s",
    "visit",
    "level",
    "atr",
    "current_atr",
    "excursion",
    "band",
    "origin_s",
    "pivot_s",
    "turn_s",
    "quality",
    *m12_swing.FEATURES[: m12_swing.FEATURES.index("g_decision")],
)
PATH = (
    "entry_s",
    "entry",
    "split_s",
    "split",
    "split_reason",
    "split_low",
    "split_high",
    "exit_s",
    "exit",
    "reason",
    "wait",
)
COLUMNS = (
    *VISIT,
    "trigger",
    "mark",
    "rule",
    "status",
    "confirmed",
    *(f"{prefix}_{name}" for prefix in DELAYS for name in PATH),
)


class _Watch(NamedTuple):
    first: int
    parent: int  # = first on initial contacts, original break on retests
    visit: int
    resolution: int | None
    d: int
    origin: int
    pivot: int
    height: float
    band: float


def _watches(day, t, p, start, atr):
    """Preserve unresolved visits. Only an earlier confirmed break can arm a retest."""
    for i, d, base, pivot, height, band in _contacts(p, start, atr):
        if not eligible(day, t[i], 30):
            continue
        stop = start.searchsorted(start[i], side="right")
        x = d * (p[i:stop] - p[pivot])
        hits = np.flatnonzero(abs(x) >= height / 2)
        j = i + hits[0] if len(hits) else None
        yield _Watch(i, i, i, j, d, base, pivot, height, band)
        if j is None or x[j - i] < 0 or not eligible(day, t[j], 30):
            continue
        returns = np.flatnonzero(x[j - i + 1 :] <= band)
        if not len(returns):
            continue
        k = j + 1 + returns[0]
        if eligible(day, t[k], 30):
            pos = hits.searchsorted(k - i)
            last = i + hits[pos] if pos < len(hits) else None
            yield _Watch(i, j, k, last, d, base, pivot, height, band)


def _prices(day, t, p, k, j, confirmed):
    """Use one continuity check, including the last move preceding the visit."""
    w = _window(day, t, p, t[k], t[k])
    for delay in DELAYS.values():
        e = t.searchsorted(t[k] + delay)
        full = _settle(t, p, w, e, delay, 1, None)
        # A committed early entry pays fees even if the same observed mark fills
        # its already-sent exit. Do not condition the early fill on a future hit.
        split = full
        if j is not None and t[j] + delay < w.due:
            due = t[j] + delay
            early = w._replace(due=due, deadline=t.searchsorted(due))
            split = _settle(t, p, early, e, delay, 1, None)
        wait = confirmed and split.reason == "time" and split.exit_s < w.due
        yield from ((t[e], p[e]) if e < w.cut else (np.nan, np.nan))
        yield from (split.exit_s, np.nan if split.exit is None else split.exit, split.reason)
        if split.exit is None:
            yield from (np.nan, np.nan)
        else:
            observed = p[e : t.searchsorted(split.exit_s) + 1]
            yield from (observed.min(), observed.max())
        yield from (full.exit_s, np.nan if full.exit is None else full.exit, full.reason, int(wait))


def visits(day, raw, *, data=Path("data"), seconds=False):
    """Record each eligible visit before consulting the end of its watch.

    The late and quality screens at a future crossing affect confirmed and
    wait, never the inclusion of a visit. A failed first screen at an earlier
    break does prevent that break from spawning a usable retest.
    """
    raw = np.asarray(raw)
    t, p = _tape(raw)
    if not len(t):
        return pd.DataFrame(columns=COLUMNS)
    if t[-1] >= 82800:
        raise ValueError("Expected session seconds before 82800")
    start, _, atr = m12_swing._history(day, t, p)
    watches = list(_watches(day, t, p, start, atr))
    if not watches:
        return pd.DataFrame(columns=COLUMNS)
    checks = [
        (w.first, w.parent, w.visit, w.visit if w.resolution is None else w.resolution)
        for w in watches
    ]
    quality = m5_quality.assess(day, raw, np.asarray(checks).ravel(), data=data, seconds=seconds)
    ok = quality.ok.to_numpy().reshape(-1, 4)
    rows = []
    for index, (i, _, k, j, d, base, pivot, height, band) in enumerate(watches):
        if not ok[index, :3].all():
            continue
        turn, attacks = _attacks(t, p, base, pivot, i, d, atr[pivot], band)
        prefix = (
            day,
            t[i],
            d,
            1 if k == i else 2,
            t[k],
            p[k],
            p[pivot],
            atr[pivot],
            atr[k],
            height,
            band,
            t[base],
            t[pivot],
            turn,
            quality.quality.iat[4 * index + 2],
            *attacks,
        )
        if j is None:
            outcome, status = (np.nan, np.nan, np.nan), "pending"
        else:
            outcome = (t[j], p[j], 1 if p[j] > p[pivot] else -1)
            if not eligible(day, t[j], 30):
                status = "late"
            else:
                status = "confirmed" if ok[index, 3] else "quality"
        confirmed = status == "confirmed"
        prices = _prices(day, t, p, k, j, confirmed)
        rows.append((*prefix, *outcome, status, int(confirmed), *prices))
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out.sort_values(["visit_s", "s", "d", "stage"], ignore_index=True)
