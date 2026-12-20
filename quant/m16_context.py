"""As-of NQ, RTY, VIX and matched ES volume for the V16 first-visit study."""

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import STALE
from .m12_context import CLOSE, OPEN, _minutes, _volume
from .m12_execution import _tape
from .m12_swing import _history

KEY = ["date", "s", "d"]
INPUT = [*KEY, "stage", "visit_s", "visit", "level", "pivot_s", "current_atr"]
EMBARGO = 6
LAGS = ("1m", "5m", "pivot")
FEATURES = (
    *(f"c_{name}_{lag}" for name in ("nq", "rty") for lag in LAGS),
    "c_vix_easing",
    "c_volume_surge",
    "c_volume_pressure",
    "c_volume_change",
)
CLOCKS = (
    "peer_s",
    "start_1m",
    "start_5m",
    "pivot_s",
    "volume_m",
    "pivot_m",
    "nq_age",
    "rty_age",
    "vix_age",
)
AUDIT = (*CLOCKS, *(f"{name}_ok" for name in FEATURES))


def _fresh(q, t, start, vix):
    """Require changed marks following a gap, missing value, freeze or implausible jump."""
    valid = np.isfinite(q) & (q > 0)
    price = np.where(valid, q, 1.0)
    jumps = abs(np.diff(price)) > price[:-1] * (0.05 if vix else 0.005)
    broken = (start == np.arange(len(t))) | ~valid
    broken[1:] |= ~valid[:-1] | jumps
    changed = ~broken & np.r_[False, np.diff(price) != 0]
    moved = np.maximum.accumulate(np.where(changed, t, -STALE))
    # The first changed mark after a freeze is itself the reset, not proof of continuity.
    broken[1:] |= (t[1:] - moved[:-1] >= STALE) & changed[1:]
    began = np.maximum.accumulate(np.where(broken, t, -1))
    age = np.where(valid & (moved > began), np.minimum(STALE, t - moved), -1)
    return price, began, age


def _peers(t, p, start, raw, pivot, i, atr, d, out, audit):
    cutoff = t[i] - EMBARGO
    clocks = np.column_stack((cutoff - 60, cutoff - 300, t[pivot]))
    right = t.searchsorted(cutoff, side="right") - 1
    left = t.searchsorted(clocks, side="right") - 1
    audit["peer_s"] = np.where(right >= 0, t[right], -1)
    audit["start_1m"], audit["start_5m"] = np.where(left >= 0, t[left], -1)[:, :2].T
    right = np.maximum(right, 0)
    left = np.maximum(left, 0)
    delay = cutoff - t[right]
    lags = clocks - t[left]
    base = (
        (start[i, None] <= left)
        & (left < right[:, None])
        & (lags >= 0)
        & (lags <= MAX_GAP)
        & (delay[:, None] >= 0)
        & (delay[:, None] <= MAX_GAP)
    )
    minutes = np.column_stack((np.ones(len(i)), np.full(len(i), 5), (t[right] - t[pivot]) / 60))
    scale = atr[:, None] * np.sqrt(np.maximum(1.0, minutes))
    for name, q in zip(("nq", "rty", "vix"), raw[:, 2:].T, strict=True):
        vix = name == "vix"
        value, began, age = _fresh(q, t, start, vix)
        limit = 90 if vix else 30
        audit[f"{name}_age"] = np.where(delay >= 0, age[right], -1)
        good = (
            base
            & (age[left] >= 0)
            & (age[left] + lags < limit)
            & (age[right, None] >= 0)
            & (age[right, None] + delay[:, None] < limit)
            & (t[left] >= began[right, None])
        )
        if vix:
            ok = good[:, 1] & (t[left[:, 1]] >= OPEN) & (t[i] < CLOSE)
            easing = 100 * d * np.log(value[left[:, 1]] / value[right])
            out["c_vix_easing"] = np.where(ok, easing, 0.0)
            audit["c_vix_easing_ok"] = ok
        else:
            peer = p[left] * (value[right, None] / value[left] - 1)
            relative = d[:, None] * (peer - (p[right, None] - p[left])) / scale
            for j, lag in enumerate(LAGS):
                key = f"c_{name}_{lag}"
                out[key] = np.where(good[:, j], relative[:, j], 0.0)
                audit[key + "_ok"] = good[:, j]


def measure(day, raw, events, bars=None):
    """Return model columns and a disjoint evidence table, in the incoming row order."""
    if not len(events):
        return (
            pd.DataFrame(index=events.index, columns=FEATURES, dtype=float),
            pd.DataFrame(index=events.index, columns=AUDIT, dtype=int),
        )
    e = events[INPUT]
    if (
        raw.ndim != 2
        or raw.shape[1] != 5
        or not len(raw)
        or e.duplicated(KEY).any()
        or not e.date.eq(day).all()
        or not e.stage.eq(1).all()
        or not e.d.isin((-1, 1)).all()
        or not e.visit_s.eq(e.s).all()
        or not np.isfinite(e[INPUT[1:]].to_numpy(float)).all()
    ):
        raise ValueError("Expected unique first visits on one ES session")
    raw = raw[: raw[:, 0].searchsorted(e.s.max(), side="right")]
    t, p = _tape(raw)
    i = t.searchsorted(e.s)
    pivot = t.searchsorted(e.pivot_s)
    if (
        not len(t)
        or (i >= len(t)).any()
        or (pivot >= i).any()
        or not np.array_equal(t[i], e.s)
        or not np.array_equal(t[pivot], e.pivot_s)
        or not np.array_equal(p[i], e.visit)
        or not np.array_equal(p[pivot], e.level)
    ):
        raise ValueError("Unmatched ES visit or pivot")
    start, _, atr = _history(day, t, p)
    if (
        (pivot < start[i]).any()
        or (atr[i] <= 0).any()
        or not np.allclose(atr[i], e.current_atr, rtol=0, atol=1e-10)
    ):
        raise ValueError("Interrupted pivot or incorrect as-of ES range")
    d = e.d.to_numpy()
    out, audit = {}, {"pivot_s": t[pivot]}
    _peers(t, p, start, raw, pivot, i, atr[i], d, out, audit)

    # In m12_context the count of completed minutes indexes the prior bar.
    u, v = (t[i] - 2) // 60, (t[pivot] - 2) // 60
    audit["volume_m"], audit["pivot_m"] = u - 1, v - 1
    first = np.maximum(1, (t[start[i]] + 59) // 60)
    _, matched = _minutes(t, p, bars, False)
    volume = {}
    _volume(volume, matched, u, v, first, d, atr[i])
    for name in ("surge", "pressure", "change"):
        key = "c_volume_" + name
        out[key] = volume["x_volume_" + name]
        audit[key + "_ok"] = volume["x_volume_change_ok" if name == "change" else "x_volume_ok"]

    values = pd.DataFrame(out, columns=FEATURES, index=e.index)
    flags = pd.DataFrame(audit, columns=AUDIT, index=e.index)
    if not np.isfinite(values.to_numpy()).all() or flags.isna().any().any():
        raise ValueError("Nonfinite context or incomplete evidence")
    return values.clip(-4, 4), flags.astype(int)


def features(day, raw, events, bars=None):
    return measure(day, raw, events, bars)[0]
