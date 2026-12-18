"""Lagged SPY strike concentrations and call-minus-put scenarios on ES reaction clocks."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .sp_gamma import gamma

ROOT = Path("artifacts/m8_private/option_maps")
OPEN, CLOSE, STEP, LAG = 55800, 79200, 300, 2
CLOCKS = np.arange(OPEN, CLOSE, STEP)
BUCKETS = ("zero", "week", "term")


def concentrations(surface, slots, spots):
    """Dollar gamma in millions per 1% shock, indexed by clock, expiry group, strike, right."""
    days = surface.expiry_days
    levels, index = np.unique(surface.strikes, return_inverse=True)
    if (
        np.any((days < 0) | (days > 30))
        or np.any((slots < 1) | (slots >= len(CLOCKS)))
        or np.any((spots <= 0) | ~np.isfinite(spots))
        or slots.shape != spots.shape
        or surface.asof >= surface.day
    ):
        raise ValueError("Invalid option book or five-minute observation")
    # Both calls and puts use the same lagged volatility. Only spot and time move.
    years = (days[None, :] + (390 - 5 * slots[:, None]) / 1440.0) / 365.0
    s = spots[:, None]
    factor = gamma(s, surface.strikes, surface.iv, years) * s * s / 1e6
    group = np.searchsorted([0, 7, 30], days)
    cells = group * len(levels) + index
    shape = (len(slots), len(BUCKETS), len(levels), 2)
    out = np.empty(shape)
    for right in range(2):
        amounts = factor * surface.current[:, right]
        out[..., right] = np.stack(
            [np.bincount(cells, weights=row, minlength=3 * len(levels)) for row in amounts]
        ).reshape(shape[:-1])
    if (out < 0).any() or not np.isfinite(out).all():
        raise ValueError("Invalid SPY gamma estimates")
    return levels, out


def _fields(*names):
    return [f"o_{bucket}_{name}" for bucket in BUCKETS for name in names]


FLAGS = ["o_known", "o_prev", *("o_" + b for b in BUCKETS)]
UNSIGNED = ["o_zero", *_fields("pull", "test", "size")]
SIGNED = _fields("mix", "local", "response")
CHANGES = _fields("revalue", "revision", "turn")
COLUMNS = FLAGS + _fields("share") + UNSIGNED[1:] + SIGNED + CHANGES


def unsigned(x):
    """Increment over price for observations with o_known. Exclude the constant coverage flag."""
    return x[UNSIGNED]


def signed(x):
    """Additional call-minus-put terms. Neither the inputs nor the sign identify a dealer."""
    return x[SIGNED]


def changes(x):
    """Additional repricing terms, defined only where o_prev indicates two consecutive maps."""
    return x[CHANGES]


def _locations(day, book, trigger):
    if (
        str(book["day"]) != day
        or not str(book["older"]) < str(book["recent"]) < day
        or np.any(trigger != np.floor(trigger))
        or not np.isfinite(trigger).all()
    ):
        raise ValueError("Invalid session, option dates or trigger")
    slots, strikes = book["slots"], book["strikes"]
    if (
        not len(slots)
        or slots.ndim != 1
        or not np.issubdtype(slots.dtype, np.integer)
        or slots[0] < 1
        or slots[-1] >= len(CLOCKS)
        or np.any(np.diff(slots) <= 0)
        or not len(strikes)
        or np.any(np.diff(strikes) <= 0)
        or not np.isfinite(strikes).all()
        or strikes[0] <= 0
        or book["values"].shape != (len(slots), len(BUCKETS), len(strikes), 2)
        or book["basis"].shape != slots.shape
        or book["stamps"].shape != slots.shape
    ):
        raise ValueError("Invalid SPY option map")
    lookup = np.full(len(CLOCKS), -1, dtype=int)
    lookup[slots] = np.arange(len(slots))
    k = (trigger.astype(int) - OPEN - LAG) // STEP
    available = (k >= 1) & (trigger < CLOSE)
    at = np.flatnonzero(available)
    at = at[lookup[k[at]] >= 0]
    now, before = lookup[k[at]], lookup[k[at] - 1]
    used = np.r_[now, before[before >= 0]]
    age = CLOCKS[slots[used]] - book["stamps"][used]
    if not np.all((age >= 1) & (age <= 6)) or not np.isfinite(book["basis"][used]).all():
        raise ValueError("Invalid pre-boundary observation")
    return at, now, before


def day_features(day, offers, book):
    """Price fixed strikes with no carry over a missing clock. Input order is immaterial."""
    result = np.zeros((len(offers), len(COLUMNS)))
    trigger = offers.trigger.to_numpy(float)
    at, now, before = _locations(day, book, trigger)
    if not len(at):
        return result
    q = offers.iloc[at]
    d, price, mark, atr = q[["d", "price", "trigger_mark", "atr"]].to_numpy(float).T
    if (
        not np.isin(d, [-1, 1]).all()
        or not q.plan.isin(("break", "retest", "sweep", "reject")).all()
        or not np.isfinite([price, mark, atr]).all()
        or np.any((price <= 0) | (mark <= 0) | (atr <= 0))
    ):
        raise ValueError("Invalid ES reaction")
    side = np.where(q.plan.isin(("break", "retest")), d, -d)
    values = book["values"]
    has_prev = before >= 0
    current = values[now]
    # Missing prior maps produce no changes, never a comparison with another clock.
    old = values[np.where(has_prev, before, now)]
    if not all(np.isfinite(v).all() and (v >= 0).all() for v in (current, old)):
        raise ValueError("Invalid call or put amount")
    mass = current.sum(axis=-1)
    prior = old.sum(axis=-1)
    diff = current[..., 0] - current[..., 1]
    prev_diff = old[..., 0] - old[..., 1]
    total = mass.sum(axis=(1, 2))
    old_total = prior.sum(axis=(1, 2))
    if np.any((total <= 0) | (old_total <= 0)):
        raise ValueError("Empty known map")

    # Use the same strike grid, basis and frozen ES level for *both* valuations.
    projected = 10 * book["strikes"][None, :] + book["basis"][now, None]
    width = np.maximum(2.5, 2 * atr)[:, None]
    local = np.exp(-0.5 * ((projected - price[:, None]) / width) ** 2)
    distance = (projected - mark[:, None]) / (2 * width)
    pull = distance * np.exp(-0.5 * distance**2)
    average = (total + old_total) * 0.5
    out = dict(o_known=np.ones(len(at)), o_prev=has_prev)
    for i, bucket in enumerate(BUCKETS):
        name = "o_" + bucket
        weight = mass[:, i].sum(axis=1)
        out[name] = weight > 0
        out[name + "_share"] = weight / total
        out[name + "_pull"] = (mass[:, i] * pull).sum(axis=1) / total
        out[name + "_test"] = side * (mass[:, i] * local).sum(axis=1) / total
        out[name + "_size"] = side * np.log1p(weight / 1000)
        balance = diff[:, i].sum(axis=1) / total
        out[name + "_mix"] = balance
        out[name + "_local"] = (diff[:, i] * local).sum(axis=1) / total
        out[name + "_response"] = side * balance
        out[name + "_revalue"] = side * ((mass[:, i] - prior[:, i]) * local).sum(axis=1) / average
        out[name + "_revision"] = ((diff[:, i] - prev_diff[:, i]) * local).sum(axis=1) / average
        out[name + "_turn"] = balance - prev_diff[:, i].sum(axis=1) / old_total
    result[at] = np.column_stack([out[c] for c in COLUMNS])
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite Model 8 option feature")
    return result


def features(offers, folder=ROOT):
    """Join by date and the most recent scheduled release. Output preserves the offer index."""
    if offers.date.isna().any():
        raise ValueError("Missing offer date")
    mapped = set(json.loads((folder / "manifest.json").read_text())["days"])
    result = np.zeros((len(offers), len(COLUMNS)))
    for day, ids in offers.groupby("date", sort=False).indices.items():
        if day not in mapped:
            continue
        with np.load(folder / f"{day}.npz", allow_pickle=False) as archive:
            book = dict(archive)
        result[ids] = day_features(day, offers.iloc[ids], book)
    return pd.DataFrame(result, columns=COLUMNS, index=offers.index)
