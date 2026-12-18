"""Model 9. Observable ES state for a decision on an open position."""

from math import ceil, cos, isfinite, log1p, pi, sin, sqrt

import numpy as np

from .m2_sim import MAX_GAP
from .m5_exits import STALE, TICK, end
from .m7_exit import BUFFER, HOLD

PLANS = ("sweep", "reject", "break", "retest")
LOOKBACK = 300


def _prefix(raw, row, entry_s, now):
    """Locate exact clocks and keep only the uninterrupted history available now."""
    if raw.ndim != 2 or raw.shape[1] != 5:
        raise ValueError("Expected the five-column Model 2 snapshot tape")
    clocks = (row.s, row.trigger, entry_s, now)
    if not row.s <= row.trigger <= entry_s <= now or any(v != int(v) for v in clocks):
        raise ValueError("Invalid decision sequence")
    k = int(raw[:, 0].searchsorted(now))
    if k == len(raw) or raw[k, 0] != now:
        raise ValueError("Missing decision mark")
    # Pre-trigger features need five minutes, plus enough history to spot a freeze.
    start = max(0, int(raw[: k + 1, 0].searchsorted(row.s - LOOKBACK - STALE)) - 1)
    a = raw[start : k + 1]
    t, p = a[:, 0], a[:, 1]
    s, g, e = t.searchsorted(clocks[:3])
    if (
        not np.array_equal(t[[s, g, e]], clocks[:3])
        or p[s] != row.mark
        or p[g] != row.trigger_mark
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (p % TICK).any()
        or (np.diff(t) <= 0).any()
    ):
        raise ValueError("Missing or misaligned ES mark")
    change = np.diff(p)
    moved = np.maximum.accumulate(np.where(np.r_[True, change != 0], t, t[0]))
    reset = (np.diff(t) > MAX_GAP) | (abs(change) > 0.005 * p[:-1]) | (t[1:] - moved[:-1] >= STALE)
    if row.date < "2021-06-28":
        reset |= (t[1:] >= 81000) & (t[:-1] < 81000)
    cuts = np.flatnonzero(reset)
    first = int(cuts[-1] + 1) if len(cuts) else 0
    if first > s or not end(row.date, now) or end(row.date, row.s) != end(row.date, now):
        raise ValueError("Interrupted observation path")
    return a[first:], s - first, g - first, e - first


def _shape(t, x, atr):
    """Signed price-step imbalance, net travel, volatility and changes per minute."""
    step = np.diff(x)
    n = np.count_nonzero(step)
    minutes = max(1.0, t[-1] - t[0]) / 60
    unit = atr * sqrt(minutes)
    net = x[-1] - x[0]
    return dict(
        move=net / unit,
        efficiency=net / max(TICK, abs(step).sum()),
        pressure=np.sign(step).sum() / max(1, n),
        location=(2 * x[-1] - x.max() - x.min()) / max(TICK, np.ptp(x)),
        volatility=log1p(sqrt(step @ step) / unit),
        pace=log1p(n / minutes),
    )


def _peers(window, side, atr):
    """Compare simultaneous endpoint returns. No interpolation across missing peers."""
    t, es, nq, rty, vix = window.T
    unit = atr * sqrt(max(1.0, t[-1] - t[0]) / 60)
    out = {}
    for name, p in (("nq", nq), ("rty", rty)):
        valid = isfinite(p[0]) and isfinite(p[-1]) and min(p[0], p[-1]) > 0
        move = (p[-1] - p[0]) / p[0] if valid else 0.0
        valid = valid and abs(move) < 0.05 and len(p) > 1
        out[name + "_known"] = valid
        out[name + "_gap"] = side * (es[0] * move - (es[-1] - es[0])) / unit if valid else 0.0
    ok = isfinite(vix[0]) and isfinite(vix[-1]) and min(vix[0], vix[-1]) > 0 and len(vix) > 1
    out["vix_known"] = ok
    out["vix_easing"] = side * (vix[0] - vix[-1]) if ok else 0.0
    return out


def features(raw, row, entry_s, now, width) -> dict[str, float]:
    """State at an observed entry, later mark, target touch or delayed first fill.

    raw is a validated m2 tape (second, ES, NQ, RTY, VIX). row is a Model 8
    free_signals tuple. Use its actual forecast side even when it opposes the
    setup. width is the structural stop distance fixed before entering. The
    caller controls eligibility and orders. No leg outcome is needed here.
    """
    side, atr = row.side, row.atr
    if (
        side not in (-1, 1)
        or row.cue not in (-1, 1)
        or row.plan not in PLANS
        or not row.lo <= row.price <= row.hi
        or not row.lo <= row.mark <= row.hi
        or any(not isfinite(v) or v <= 0 for v in (width, atr, row.z_pts))
        or not isfinite(row.score)
        or row.score < 0
    ):
        raise ValueError("Invalid setup or scale")
    a, s, g, e = _prefix(raw, row, entry_s, now)
    t, p = a[:, 0], a[:, 1]
    x = side * (p - p[e])
    leg = x[e:]
    age = now - entry_s
    target = TICK * ceil(0.5 * row.z_pts / TICK)
    touched = np.flatnonzero(leg >= target)
    hit = int(touched[0]) if len(touched) else None
    angle = 2 * pi * now / 86400
    due = min(entry_s + HOLD, end(row.date, entry_s) - BUFFER)
    edge = row.hi if side == 1 else row.lo
    through = side * (p[e:] - edge) > 0
    dt = np.diff(t[e:])
    peak = np.maximum.accumulate(leg)
    changes = np.sign(np.diff(leg))
    changed = changes[changes != 0]
    setup = dict(
        side=side,
        agreement=side == row.cue,
        score=log1p(row.score),
        **{name: row.plan == name for name in PLANS},
        prior_level=row.level.startswith("prior_"),
        swing_level=row.level.startswith("swing_"),
        average_level="vwap" in row.level or row.level.startswith("value_"),
        opening_level=row.level.startswith(("opening_", "initial_balance_", "overnight_")),
        atr=log1p(atr),
        width=width,
        target_ratio=target / width,
        band=(row.hi - row.lo) / atr,
        level_at_trigger=side * (p[g] - row.price) / atr,
        reaction_age=log1p(row.trigger - row.s),
        reaction_efficiency=(x[g] - x[s]) / max(TICK, abs(np.diff(x[s : g + 1])).sum()),
        entry_drift=-x[g] / atr,
        clock_sin=sin(angle),
        clock_cos=cos(angle),
        cash=55800 <= now < 79200,
        opening=55800 <= now < 59400,
        closing=75600 <= now < 79200,
        age=log1p(age),
        minutes_left=max(0, due - now) / 60,
    )
    path = dict(
        profit=leg[-1] / width,
        favorable=peak[-1] / width,
        adverse=-leg.min() / width,
        drawdown=(peak - leg).max() / width,
        giveback=(peak[-1] - leg[-1]) / width,
        profit_time=dt @ ((leg[:-1] > 0) & (leg[1:] > 0)) / max(1, age),
        clear_time=dt @ (through[:-1] & through[1:]) / max(1, age),
        clear_now=side * (p[-1] - edge) / width,
        flips=np.count_nonzero(changed[1:] != changed[:-1]) / max(1, len(changed) - 1),
        target_seen=hit is not None,
        overshoot=(leg[hit] - target) / atr if hit is not None else 0.0,
        since_target=(leg[-1] - leg[hit]) / atr if hit is not None else 0.0,
    )
    # Use the last observation at or before each boundary. A shorter available
    # history near a reset is described by coverage, never filled from the future.
    b = max(0, t.searchsorted(row.trigger - LOOKBACK, side="right") - 1)
    pre = _shape(t[b : g + 1], x[b : g + 1], atr)
    trade = _shape(t[e:], leg, atr)
    path.update(
        pre_coverage=min(1, (t[g] - t[b]) / LOOKBACK),
        pre_move=pre["move"],
        pre_volatility=pre["volatility"],
        pre_pace=pre["pace"],
        efficiency=trade["efficiency"],
        pressure=trade["pressure"],
        pace_change=trade["pace"] - pre["pace"],
        volatility_change=trade["volatility"] - pre["volatility"],
    )
    for lag in (30, LOOKBACK):
        j = max(0, t.searchsorted(now - lag, side="right") - 1)
        recent = _shape(t[j:], x[j:], atr)
        recent["coverage"] = min(1, (now - t[j]) / lag)
        path.update({f"{key}_{lag}": value for key, value in recent.items()})
    out = {**setup, **path, **_peers(a[j:], side, atr)}
    if not all(isfinite(v) for v in out.values()):
        raise ValueError("Nonfinite state")
    return {"st_" + key: float(value) for key, value in out.items()}
