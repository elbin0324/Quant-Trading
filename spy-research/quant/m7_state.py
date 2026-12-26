"""Market measurements on the observed trigger clock, in absolute market orientation."""

import numpy as np
import pandas as pd

from .m5_exits import end
from .m7_exit import distance

PLANS = ("sweep", "reject", "break", "retest")
WINDOWS = (55800, 66600)
LAGS = (60, 300, 1800, 5400)


def market(day, tape, trigger, atr):
    """Return past-only price and volume information. Never use a later tick to fill a gap."""
    t, p, nq, rty, vix, volume = tape.T
    k = t.searchsorted(trigger)
    if len(t) == 0 or (k >= len(t)).any() or not np.array_equal(t[k], trigger):
        raise ValueError("Missing trigger")
    if (np.diff(t) <= 0).any() or not np.isfinite(p).all() or not (atr > 0).all():
        raise ValueError("Invalid input tape or scale")
    reset = np.r_[True, (np.diff(t) > 10) | (np.abs(np.diff(p)) > 0.005 * p[:-1])]
    if day < "2021-06-28":
        reset[1:] |= (t[1:] >= 81000) & (t[:-1] < 81000)
    change = np.r_[True, np.diff(p) != 0] | reset
    moved = np.maximum.accumulate(np.where(change, t, 0))
    reset[1:] |= t[1:] - moved[:-1] >= 180
    start = np.maximum.accumulate(np.where(reset, np.arange(len(t)), 0))
    valid = (volume >= 0) & (volume < 50000)
    v = np.where(valid, volume, 0)
    bad = np.cumsum(~valid)
    size = np.cumsum(v)
    vp = np.cumsum(v * p)
    pressure = np.cumsum(v * np.sign(np.diff(p, prepend=p[0])))
    travel = np.cumsum(abs(np.diff(p, prepend=p[0])))
    out = {}
    for lag in LAGS:
        j = np.maximum(0, t.searchsorted(trigger - lag, side="right") - 1)
        ok = (j >= start[k]) & (t[j] >= trigger - lag - 10) & (t[j] <= trigger - lag)
        net = np.where(ok, p[k] - p[j], 0)
        unit = atr * np.sqrt(lag / 60)
        move = net / unit
        out[f"m_valid{lag}"] = ok
        out[f"m_es{lag}"] = move
        out[f"m_eff{lag}"] = net / np.maximum(0.25, travel[k] - travel[j])
        qty = size[k] - size[j]
        seen = ok & (bad[k] == bad[j]) & (qty > 0)
        out[f"m_flowok{lag}"] = seen
        out[f"m_flow{lag}"] = np.where(seen, (pressure[k] - pressure[j]) / np.maximum(1, qty), 0)
        out[f"m_vwap{lag}"] = np.where(
            seen, (p[k] - (vp[k] - vp[j]) / np.maximum(1, qty)) / unit, 0
        )
        peers = []
        for name, q in (("nq", nq), ("rty", rty)):
            present = ok & (q[j] > 0) & (q[k] > 0) & np.isfinite(q[j]) & np.isfinite(q[k])
            ret = np.divide(q[k] - q[j], q[j], out=np.zeros(len(k)), where=present)
            present &= abs(ret) < 0.05
            value = np.where(present, ret * p[k] / unit, 0)
            out[f"m_{name}ok{lag}"] = present
            out[f"m_{name}{lag}"] = value
            peers.append(value)
        match = out[f"m_nqok{lag}"] & out[f"m_rtyok{lag}"]
        peer = (peers[0] + peers[1]) * 0.5
        out[f"m_gap{lag}"] = np.where(match, peer - move, 0)
        out[f"m_agree{lag}"] = np.where(
            match & (peers[0] * move > 0) & (peers[1] * move > 0), move, 0
        )
        out[f"m_divergence{lag}"] = np.where(match, np.abs(peers[0] - peers[1]), 0)
        vok = ok & (vix[j] > 0) & (vix[k] > 0) & np.isfinite(vix[j]) & np.isfinite(vix[k])
        out[f"m_fear{lag}"] = np.where(vok, vix[k] - vix[j], 0)
    for name, anchor in (("evening", 60), ("open", 55800), ("late", 57600)):
        j = t.searchsorted(anchor)
        found = j < len(t) and t[j] <= anchor + 10
        seen = (k >= j) & (start[k] <= j) & found
        out["m_has_" + name] = seen
        out["m_from_" + name] = np.where(seen, (p[k] - p[min(j, len(p) - 1)]) / atr, 0)
    return pd.DataFrame(out, dtype=float)


def prepare(day, tape, offers, daily, prior_close=None):
    s = offers.trigger.to_numpy(int)
    atr = offers.atr.to_numpy(float)
    z = market(day, tape, s, atr)
    for k, v in daily.items():
        # The end of the Cboe calculation window plus the stated delay.
        z[k] = np.where(s >= 8100, float(v), 0.0)
    z["m_prior_ok"] = float(prior_close is not None)
    z["m_from_prior"] = (
        (offers.trigger_mark.to_numpy() - prior_close) / atr if prior_close is not None else 0.0
    )
    z["z_d"] = offers.d.to_numpy(float)
    z["z_clock"] = s
    z["z_pts"] = [distance(v) for v in atr]
    z["z_minutes"] = np.minimum(90, [(end(day, t) - t - 36) / 60 for t in s])
    for p in PLANS:
        z["z_plan_" + p] = (offers.plan.to_numpy() == p).astype(float)
    for j in (1, 2, 3):
        z[f"m_sin{j}"] = np.sin(2 * np.pi * j * s / 86400)
        z[f"m_cos{j}"] = np.cos(2 * np.pi * j * s / 86400)
    z["m_open_hour"] = ((s >= 55800) & (s < 59400)).astype(float)
    z["m_last_hour"] = ((s >= 75600) & (s < 79200)).astype(float)
    z["m_europe"] = ((s >= 28800) & (s < 39600)).astype(float)
    # Each weight is measurable when the current batch arrives. Later signals are irrelevant.
    if (np.diff(s) < 0).any():
        raise ValueError("Out of order triggers")
    count = s.searchsorted(s, side="right") - s.searchsorted(s - 1800, side="right")
    z["z_recent"] = count
    return z
