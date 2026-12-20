"""Market-only direction inputs at historical grid points and actual decisions."""

import numpy as np
import pandas as pd

from . import m5_quality
from .m2_sim import MAX_GAP
from .m5_exits import STALE, eligible
from .m12_execution import _tape
from .m12_swing import _history

FEATURES = (
    "p_sin",
    "p_cos",
    "p_sin2",
    "p_cos2",
    "p_local",
    "p_z60",
    "p_z180",
    "p_gap",
    "p_v",
    "p_v60",
    "p_v180",
)
KEY = ["date", "trigger"]
_SLOTS = np.arange(1800, 82800, 1800)


def _training(day, raw, t, atr):
    """First eligible observation at or after each half hour, without substitutions."""
    i = t.searchsorted(_SLOTS)
    i = i[i < len(t)]
    close = np.array([eligible(day, s, 30) for s in t[i]], dtype=bool)
    i = i[close & (t[i] - _SLOTS[: len(i)] <= MAX_GAP) & (atr[i] > 0)]
    ok = m5_quality.assess(day, raw, i).ok.to_numpy()
    return i[ok]


def _ratio(q, t, start, left, right):
    """Require fresh, continuous peer prices at both endpoints as in Model 12."""
    valid = np.isfinite(q) & (q > 0)
    q = np.where(valid, q, 1.0)
    broken = (start == np.arange(len(t))) | ~valid
    broken[1:] |= ~valid[:-1] | (abs(np.diff(q)) > 0.005 * q[:-1])
    changed = ~broken & np.r_[False, np.diff(q) != 0]
    moved = np.maximum.accumulate(np.where(changed, t, -STALE))
    broken[1:] |= (t[1:] - moved[:-1] >= STALE) & changed[1:]
    began = np.maximum.accumulate(np.where(broken, t, -1))
    fresh = valid & (moved > began) & (t - moved < 30)
    ok = fresh[left] & fresh[right] & (t[left] >= began[right])
    return np.where(ok, q[right] / q[left], np.nan)


def _values(raw, t, p, start, i, a):
    """Compute all returns in ES points, oriented toward the long side."""
    previous = t.searchsorted(t[i, None] - [300, 3600, 10800], side="right") - 1
    recent, middle, old = np.maximum(0, previous).T
    local_ok, middle_ok, old_ok = (previous >= start[i, None]).T
    nq, rty = (_ratio(q, t, start, recent, i) for q in raw[:, 2:4].T)
    peer = p[recent] * ((nq + rty) / 2 - 1)
    delta = p[i] - p[recent]

    def move(points, minutes, valid):
        return np.where(valid, np.clip(points / (a * np.sqrt(minutes)), -4, 4), 0.0)

    local = move(delta, 5, local_ok)
    z60 = move(p[recent] - p[middle], 55, middle_ok)
    z180 = move(p[recent] - p[old], 175, old_ok)
    gap = move(peer - delta, 5, local_ok & np.isfinite(peer))
    v = np.clip(np.log2(a), -2, 2)
    angle = 2 * np.pi * t[i] / 86400
    return (
        np.sin(angle),
        np.cos(angle),
        np.sin(2 * angle),
        np.cos(2 * angle),
        local,
        z60,
        z180,
        gap,
        v,
        v * z60,
        v * z180,
    )


def observations(day, raw, triggers=(), *, train=True):
    """Return grid inputs and unique, already-screened V13 decision inputs.

    The training clock has no effect on the event rows. No order outcomes
    or proposal scores are needed to construct either feature set.
    """
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5 or not len(raw) or raw[-1, 0] >= 82800:
        raise ValueError("Expected a nonempty M2 session tape")
    t, p = _tape(raw)
    start, _, atr = _history(day, t, p)
    grid = _training(day, raw, t, atr) if train else np.empty(0, dtype=int)
    clocks = np.unique(triggers)
    event = t.searchsorted(clocks)
    if (event == len(t)).any() or (t[event] != clocks).any() or (atr[event] <= 0).any():
        raise ValueError("Missing or interrupted event clock")
    i = np.concatenate((grid, event))
    values = _values(raw, t, p, start, i, atr[i])
    if not np.isfinite(values).all():
        raise ValueError("Incomplete prior inputs")
    frame = pd.DataFrame(dict(date=day, trigger=t[i], **dict(zip(FEATURES, values, strict=True))))
    samples = frame.iloc[: len(grid)].assign(mark=p[grid], current_atr=atr[grid])
    return samples, frame.iloc[len(grid) :].reset_index(drop=True)
