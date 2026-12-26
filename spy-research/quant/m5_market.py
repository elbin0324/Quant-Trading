"""Model 5 market-only learner. Train on a regular clock, score at level contacts."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import m5_exits
from .m2_sim import MAX_GAP, USD

VERSION = "mes-market-5"
OPEN, CLOSE = 55800, 79200
CLOCK = np.r_[900:OPEN:900, OPEN:CLOSE:300, CLOSE:82800:900]
LAGS = (15, 60, 300, 900, 3600)
DIRECTIONAL = (
    *(f"g_es_{lag}" for lag in LAGS),
    "g_nq_60",
    "g_nq_300",
    "g_rty_60",
    "g_rty_300",
    "g_flow_60",
    "g_flow_300",
    "g_position_900",
    "g_session",
    "g_cash",
    "g_opening",
)
FEATURES = ("g_stale", "g_atr", "g_rv_300", *DIRECTIONAL)


def _history(t, p, reset):
    """Last reset and last price change at each observation, inclusive."""
    delta = np.diff(p)
    reset = reset | np.r_[True, abs(delta) > 0.005 * p[:-1]]
    changed = reset | np.r_[True, delta != 0]
    moved = np.maximum.accumulate(np.where(changed, t, 0))
    reset |= np.r_[False, t[1:] - moved[:-1] >= m5_exits.STALE]
    return np.maximum.accumulate(np.where(reset, np.arange(len(t)), 0)), moved


def _atr(t, p, i, start):
    """Use only prior whole observed minutes in the same uninterrupted segment."""
    first = np.r_[0, np.flatnonzero(np.diff(t // 60)) + 1]
    prev = p[np.maximum(0, first - 1)]
    prev = np.where(first == start[first], p[first], prev)
    high = np.maximum(np.maximum.reduceat(p, first), prev)
    low = np.minimum(np.minimum.reduceat(p, first), prev)
    minute = first.searchsorted(i, side="right") - 1
    earliest = first[np.maximum(0, minute - 20)]
    ok = (minute >= 20) & (earliest >= start[i]) & (t[earliest] % 60 <= MAX_GAP)
    ranges = (high - low)[np.maximum(0, minute[:, None] - np.arange(1, 21))]
    atr = (ranges.sum(axis=1) - ranges.min(axis=1) - ranges.max(axis=1)) / 18
    return np.maximum(0.5, atr), ok


def _state(day, a, i):
    t, p, nq, rty, _, volume = a.T
    # Preserve the old 16:15–16:30 pause even if the source carries marks.
    limit = m5_exits.end(day, 0)
    closed = (t >= limit) & (t < 81000)
    reset = np.r_[True, (np.diff(t) > MAX_GAP) | closed[:-1]] | closed
    start, moved = _history(t, p, reset)
    atr, ready = _atr(t, p, i, start)
    s = t[i]
    stale = ~ready | (s - moved[i] >= 30) | closed[i]
    out = {"g_stale": stale, "g_atr": atr}
    # Signed volume is a proxy from changes in sampled prices, not aggressor data.
    valid = (volume >= 0) & (volume < 50000)
    qty = np.where(valid, volume, 0)
    total = qty.cumsum()
    pressure = (qty * np.sign(np.diff(p, prepend=p[0]))).cumsum()
    bad = (~valid).cumsum()
    peers = {}
    for name, q in (("nq", nq), ("rty", rty)):
        missing = ~np.isfinite(q) | (q <= 0)
        q = np.where(missing, 1.0, q)
        peers[name] = q, *_history(t, q, reset | missing)
    for lag in LAGS:
        j = np.maximum(0, t.searchsorted(s - lag, side="right") - 1)
        ok = (j >= start[i]) & (t[j] <= s - lag)
        scale = atr * np.sqrt(lag / 60)
        change = p[i] - p[j]
        out[f"g_es_{lag}"] = np.where(ok, change / scale, 0)
        if lag == 900:
            spans = (p[left : right + 1] for left, right in zip(j, i))
            out["g_position_900"] = np.array(
                [(v[-1] - (v.min() + v.max()) / 2) * 2 / max(0.25, np.ptp(v)) for v in spans]
            )
        if lag not in (60, 300):
            continue
        vol = total[i] - total[j]
        out[f"g_flow_{lag}"] = np.where(
            (bad[i] == bad[j]) & (vol > 0), (pressure[i] - pressure[j]) / np.maximum(1, vol), 0
        )
        for name, (q, peer_start, last) in peers.items():
            active = (j >= peer_start[i]) & (last[i] > t[j])
            diff = p[j] * (q[i] / q[j] - 1) - change
            out[f"g_{name}_{lag}"] = np.where(active, diff / scale, 0)
    # Five-second realized volatility, with no interpolation between marks.
    past = t.searchsorted(s[:, None] - np.arange(300, -1, -5), side="right") - 1
    rv = np.linalg.norm(np.diff(p[np.maximum(0, past)], axis=1), axis=1)
    out["g_rv_300"] = rv / (atr * np.sqrt(5))
    for name, clock in (("g_session", 60), ("g_cash", OPEN), ("g_opening", OPEN)):
        left = min(t.searchsorted(clock), len(t) - 1)
        right = i if name != "g_opening" else min(t.searchsorted(OPEN + 1800), len(t) - 1)
        available = (left >= start[i]) & (0 <= t[left] - clock <= MAX_GAP) & (right <= i)
        if name == "g_opening":
            available &= 0 <= t[right] - OPEN - 1800 <= MAX_GAP
        scale = atr * np.sqrt(np.maximum(1, (t[right] - t[left]) / 60))
        out[name] = np.where(available & (i >= left), (p[right] - p[left]) / scale, 0)
    return np.column_stack([out[key] for key in FEATURES])


def features(day, a, indices):
    """Market features as of each supplied tape index, independent of signal direction."""
    i = np.asarray(indices)
    if i.ndim != 1 or (
        len(i)
        and (i.dtype.kind not in "iu" or i[0] < 0 or i[-1] >= len(a) or (i[1:] < i[:-1]).any())
    ):
        raise ValueError("Expected ordered indices into the session tape")
    i = i.astype(int, copy=False)
    values = np.zeros((len(i), len(FEATURES)))
    values[:, 0] = 1
    if len(i):
        # The first minute can still show the prior close.
        tape = a[: i[-1] + 1]
        first = tape[:, 0].searchsorted(60)
        take = i >= first
        if take.any():
            values[take] = _state(day, tape[first:], i[take] - first)
    values[values[:, 0] == 1, 1:] = 0
    return pd.DataFrame(values, columns=FEATURES)


def grid(day, a):
    """Paired, filled, resolved outcomes on a clock independent of the detector."""
    t, p = a[:, 0].astype(int), a[:, 1]
    idx = t.searchsorted(CLOCK)
    idx = idx[idx < len(t)]
    idx = idx[t[idx] - CLOCK[: len(idx)] <= MAX_GAP]
    state = features(day, a, idx).to_numpy()
    rows = []
    for i, g in zip(idx, state):
        stale, atr = g[:2]
        if stale:
            continue
        s = int(t[i])
        for minutes in m5_exits.MINUTES:
            pts = m5_exits.distance(atr, minutes)
            if pts is None or not m5_exits.eligible(day, s, minutes):
                continue
            pair = m5_exits.replay(day, t, p, i, minutes, pts)
            if any(r["reason"] in ("cancel", "unresolved") for r in pair.values()):
                continue
            rows.append((day, s, minutes, pts, *g, pair[1]["gross"], pair[-1]["gross"]))
    return pd.DataFrame(rows, columns=["date", "s", "minutes", "pts", *FEATURES, "long", "short"])


def _design(x):
    s, minutes, pts, atr, rv = x[["s", "minutes", "pts", "g_atr", "g_rv_300"]].to_numpy(float).T
    if (
        not np.isfinite([s, minutes, pts, atr, rv]).all()
        or not np.isin(minutes, m5_exits.MINUTES).all()
        or np.any((atr <= 0) | (pts <= 0) | (s < 0) | (s >= 82800) | (s % 1 != 0))
    ):
        raise ValueError("Expected valid seconds, positive ATR, stop distance and 10 or 30 minutes")
    phase = np.searchsorted([28800, 52200, OPEN, OPEN + 3600, CLOSE - 3600, CLOSE], s, side="right")
    clock = np.eye(7)[phase]
    cash = np.where((s >= OPEN) & (s < CLOSE), 1.0, -1.0)
    surge = np.clip(np.log2(np.maximum(0.25, rv)), -1, 1)
    width = atr * np.sqrt(np.pi * minutes / 8) / pts
    risk = np.column_stack((clock, np.log2(atr), surge, width))
    moves = x[list(DIRECTIONAL)].to_numpy(float, copy=True)
    if not np.isfinite(moves).all():
        raise ValueError("Nonfinite directional input")
    # Keep the scales stable across fit dates and prevent extrapolation on shocks.
    moves[:, DIRECTIONAL.index("g_flow_60")] *= 4
    moves[:, DIRECTIONAL.index("g_flow_300")] *= 6
    moves = np.clip(moves, -2, 2)
    shared = np.column_stack(
        (
            np.ones(len(s)),
            clock,
            moves,
            moves * cash[:, None],
            moves * surge[:, None],
        )
    )
    # A common coefficient plus a smaller, opposite adjustment for the two holds.
    shift = np.where(minutes == 30, 1 / 3, -1 / 3)
    return np.column_stack((shared, shared * shift[:, None])), risk, width


def _ridge(z, y, w, penalty):
    gram = (z.T * w) @ z
    return np.linalg.solve(gram + penalty * np.eye(len(gram)), z.T @ (w * y))


def fit(x, y, *, weights=None):
    """Fit the signed contrast with pilot weights or supplied decision-time weights."""
    if not len(x) or not x.index.equals(y.index) or x["g_stale"].any():
        raise ValueError("Expected nonempty paired grid rows with valid market history")
    dates = x.date.to_numpy(dtype="datetime64[D]")
    if np.isnat(dates).any():
        raise ValueError("Missing market training date")
    dates = dates.astype(int)
    slot = dates * 48 + x.s.to_numpy(int) // 1800
    _, group, size = np.unique(slot, return_inverse=True, return_counts=True)
    if weights is None:
        weights = np.exp2((dates - dates.max()) / 365) / size[group]
    elif (
        not isinstance(weights, np.ndarray)
        or weights.shape != (len(x),)
        or weights.dtype.kind not in "iuf"
        or not np.isfinite(weights).all()
        or (weights <= 0).any()
    ):
        raise ValueError("Expected one finite positive weight per market row")
    contrast = (y.long.to_numpy(float) - y.short.to_numpy(float)) / (
        2 * USD * x.pts.to_numpy(float)
    )
    z, risk, width = _design(x)
    if not all(np.isfinite(v).all() for v in (z, risk, contrast)):
        raise ValueError("Nonfinite market input or outcome")
    # Feasible weighted least squares. Limit outliers only in the noise model.
    # The fitted contrast includes the full size of every loss and every gain.
    correction = _ridge(risk, np.minimum(9, contrast**2) - width**2, weights, 256)
    variance = np.clip(width**2 + risk @ correction, 0.25, 4)
    beta = _ridge(z, contrast, weights / variance, 1024)
    return dict(
        version=VERSION,
        trained_through=str(x.date.max()),
        n_train=len(x),
        n_half_hours=len(size),
        variance_coef=correction.tolist(),
        coef=beta.tolist(),
    )


def predict(model, x):
    """Return [D, C] in gross USD, positive D favoring long. No shared path premium."""
    if model["version"] != VERSION:
        raise ValueError("Unknown market learner version")
    out = np.zeros((len(x), 2))
    current = x.g_stale.to_numpy() == 0
    if current.any():
        z, _, _ = _design(x.loc[current])
        out[current, 0] = (z @ model["coef"]) * USD * x.loc[current, "pts"].to_numpy(float)
    if not np.isfinite(out).all():
        raise ValueError("Nonfinite market prediction")
    return out
