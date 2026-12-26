"""As-of ES path, sampled activity, intermarket and options features for Model 4.

The detector owns resets, candidate selection and publication of option maps.
This module never chooses entries. See docs/m4-context.md for units and coverage.
"""

from math import isfinite, log1p, sqrt

import numpy as np

_GRID = np.arange(-900, 1, 5)
_TICK = 0.25


def _path(tape, index, five, side, scale):
    # Raw extrema and path length include every observation. Only RV and
    # cross-market co-movement use returns on the common five-second clock.
    j900, j600, j300, j60, j30, j15 = index[[0, -121, -61, -13, -7, -4]]
    p = tape[:, 1]
    mark = p[-1]
    x = {}
    ranges = {}
    mids = {}
    for seconds, j in ((15, j15), (60, j60), (300, j300), (900, j900)):
        high, low = p[j:].max(), p[j:].min()
        ranges[seconds] = high - low
        x[f"ctx_es_move_{seconds}"] = side * (mark - p[j]) / scale
        if seconds >= 300:
            mids[seconds] = (high + low) / 2
            x[f"ctx_es_position_{seconds}"] = (
                side * 2 * (mark - mids[seconds]) / max(_TICK, high - low)
            )
    for short, long in ((15, 60), (60, 300), (300, 900)):
        x[f"ctx_es_compression_{short}"] = ranges[short] / max(_TICK, ranges[long])

    old = p[j600 : j300 + 1]
    old_mid = (old.max() + old.min()) / 2
    prior = p[j300 : j15 + 1]
    edge = prior.max() if side > 0 else prior.min()
    d = np.diff(p[j300:])
    k60, k15 = j60 - j300, j15 - j300
    travel = np.abs(d)
    for seconds, k in ((15, k15), (60, k60), (300, 0)):
        x[f"ctx_es_eff_{seconds}"] = side * (mark - p[j300 + k]) / max(_TICK, travel[k:].sum())
    sign = np.sign(d) * side
    moved = sign[k60:][sign[k60:] != 0]
    squares = d[k60:] ** 2
    rv = np.diff(five[-61:]) ** 2
    fast = rv[-12:].sum()
    slow = rv[:-12].sum()
    x.update(
        ctx_es_accel_15=side * (mark - 2 * p[j15] + p[j30]) / scale,
        ctx_es_break_300=side * (mark - edge) / scale,
        ctx_es_structure_300=side * (mids[300] - old_mid) / scale,
        ctx_es_rv_60=sqrt(fast) / scale,
        ctx_es_rv_300=sqrt(fast + slow) / scale,
        ctx_es_rv_ratio=sqrt((fast + _TICK**2) / (slow / 4 + _TICK**2)),
        ctx_es_jump_share=squares.max(initial=0) / max(_TICK**2, squares.sum()),
        ctx_es_move_rate=len(moved) / max(1, len(squares)),
        ctx_es_turn_60=np.count_nonzero(moved[1:] != moved[:-1]) / max(1, len(moved) - 1),
    )
    _activity(x, tape[j300:], sign, k60, k15, travel[k60:].sum() / scale)
    return x


def _activity(x, tape, sign, k60, k15, travel):
    """Use increments ending at each sample. Flat ticks carry zero signed volume."""
    v = tape[1:, 5]
    valid = (v >= 0) & (v < 50000)
    volume, duration = {}, {}
    for seconds, k in ((15, k15), (60, k60), (300, 0)):
        total = v[k:].sum() if valid[k:].all() else 0
        volume[seconds] = total
        duration[seconds] = tape[-1, 0] - tape[k, 0]
        x[f"ctx_vol_signed_{seconds}"] = (v[k:] @ sign[k:]) / total if total else 0
    for short, long in ((15, 60), (60, 300)):
        previous = volume[long] - volume[short]
        elapsed = duration[long] - duration[short]
        x[f"ctx_vol_pace_{short}"] = (
            min(20, elapsed * volume[short] / (duration[short] * previous)) if previous > 0 else 0
        )
    total = volume[60]
    recent = v[k60:]
    x.update(
        ctx_vol_known=total > 0,
        ctx_vol_known_15=volume[15] > 0,
        ctx_vol_known_300=volume[300] > 0,
        ctx_vol_log_60=log1p(total),
        ctx_vol_unchanged_60=recent[sign[k60:] == 0].sum() / total if total else 0,
        ctx_vol_burst_60=recent.max() / total if total else 0,
        ctx_vol_impact_60=log1p(1000 * travel / total) if total else 0,
    )


def _active(q):
    """Positive mark with evidence of an update in this trailing slice."""
    return q[-1] > 0 and bool(np.any((q > 0) & (q != q[-1])))


def _peer(x, name, q, es, side, scale):
    active = _active(q[-25:])
    x[name + "active"] = active
    for seconds in (15, 60, 300):
        then = q[-1 - seconds // 5]
        x[name + f"move_{seconds}"] = side * 1e4 * (q[-1] / then - 1) if active and then > 0 else 0
    x[name + "fit"] = x[name + "sync"] = x[name + "lead"] = x[name + "residual_60"] = 0
    if not active:
        return
    # End the calibration before the measured impulse. Drop both links around
    # each missing observation. Keep their positions for one-bin lag products.
    past = q[:-12]
    good = past > 0
    paired = good[1:] & good[:-1]
    n = paired.sum()
    if n < 48:
        return
    de, dq = np.diff(es[:-12]), np.diff(past)
    de = np.where(paired, de - de[paired].mean(), 0)
    dq = np.where(paired, dq - dq[paired].mean(), 0)
    norm = sqrt((de @ de) * (dq @ dq))
    if not norm:
        return
    cov = de @ dq
    x[name + "fit"] = 1
    x[name + "sync"] = cov / norm
    x[name + "lead"] = (dq[:-1] @ de[1:] - de[:-1] @ dq[1:]) / norm
    if q[-13] > 0:
        expected = cov / (dq @ dq) * (q[-1] - q[-13])
        x[name + "residual_60"] = side * (es[-1] - es[-13] - expected) / scale


def _vix(x, q, side):
    active = _active(q[-37:])
    x["ctx_vix_active"] = active
    x["ctx_vix_level"] = q[-1] if active else 0
    for seconds in (60, 300):
        prior = q[: -seconds // 5]
        x[f"ctx_vix_move_{seconds}"] = (
            side * (prior[-1] - q[-1]) if active and _active(prior[-37:]) else 0
        )


def _options(x, wall, prev_wall, side, level, scale):
    """Strike moves exclude changes attributable to the SPY-to-ES basis."""
    present = wall is not None and len(wall) == 9 and all(map(isfinite, wall))
    paired = (
        present and prev_wall is not None and len(prev_wall) == 9 and all(map(isfinite, prev_wall))
    )
    w = wall if present else (0.0,) * 9
    prior = prev_wall if paired else w
    x.update(
        ctx_opt_present=present,
        ctx_opt_prev=paired,
        ctx_opt_call_dist=side * (w[0] - level) / scale if present else 0,
        ctx_opt_put_dist=side * (w[1] - level) / scale if present else 0,
        ctx_opt_call_share=w[2],
        ctx_opt_put_share=w[3],
        ctx_opt_expiry=w[4],
        ctx_opt_imbalance=w[5],
        ctx_opt_log_gamma=w[6],
        ctx_opt_dcall_share=w[2] - prior[2],
        ctx_opt_dput_share=w[3] - prior[3],
        ctx_opt_dexpiry=w[4] - prior[4],
        ctx_opt_dimbalance=w[5] - prior[5],
        ctx_opt_dlog_gamma=w[6] - prior[6],
        ctx_opt_call_shift=side * 10 * (w[7] - prior[7]) / scale,
        ctx_opt_put_shift=side * 10 * (w[8] - prior[8]) / scale,
    )


def features(a, i, side, level, atr, wall, prev_wall, start):
    """Return finite floats as of row i of the current ES session.

    Rows are [second, ES, NQ, RTY, VIX, ES volume increment]. ES prices and
    timestamps have passed the engine's checks. start is the first post-reset
    index, inclusive. side is the proposed trade sign and level is in ES points.
    """
    if not 0 <= start <= i < len(a):
        raise ValueError("Expected start <= signal index within the session")
    if side not in (-1, 1) or not isfinite(level) or not (isfinite(atr) and atr > 0):
        raise ValueError("Invalid trade side, reference price or ATR")
    tape = a[start : i + 1]
    clock = tape[-1, 0] + _GRID
    index = tape[:, 0].searchsorted(clock, side="right") - 1
    np.maximum(index, 0, out=index)
    grid = tape[index, :5].astype(float, copy=False)
    age = clock - grid[:, 0]
    # Never extend peers before the reset or across gaps in the reference clock.
    grid[(age < 0) | (age > 6), 2:] = np.nan
    peers = grid[:, 2:]
    peers[~np.isfinite(peers)] = np.nan
    es = grid[:, 1]
    x = _path(tape, index, es, side, atr)
    _peer(x, "ctx_nq_", grid[:, 2], es, side, atr)
    _peer(x, "ctx_rty_", grid[:, 3], es, side, atr)
    _vix(x, grid[:, 4], side)
    _options(x, wall, prev_wall, side, level, atr)
    return {name: float(value) for name, value in x.items()}
