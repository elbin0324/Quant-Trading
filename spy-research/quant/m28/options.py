"""Lagged SPY options research only. Neither holdings nor order flow are inferred.

Freeze the highest put/call strikes using data through the prior 5-minute block.
Compare their reaction, intraday gamma repricing, lagged OI shifts and simple price-grid
controls. Test an additional one-session publication lag. No social signals here.
"""

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import replace
from itertools import chain
from pathlib import Path

import numpy as np
import pandas as pd

from quant.sp_gamma import Surface, books
from quant.sp_setup import full_sessions

from .learning import TIMES
from .tape import digest, load

INPUTS = ("spy-options.csv.gz", "spy-options-2026.csv.gz")


def lagged(files, dates, lag):
    """Require consecutive scheduled prior *full* days, never skip a missing book."""
    if lag not in (1, 2):
        raise ValueError("unsupported observation lag")
    history = deque(maxlen=lag + 1)
    rows = chain.from_iterable(books(f) for f in files)
    current = next(rows, None)
    for day in dates:
        while current and current[0] < day:
            current = next(rows, None)
        if len(history) == lag + 1:
            yield day, history[-lag], history[-lag - 1]
        history.append(current[1] if current and current[0] == day else None)


def state(surface, bar, times=TIMES):
    """Walls identified in advance. Nonlinear changes do not measure new contracts."""
    t0 = np.r_[times[0] - 5, times]
    table = surface.reprice(t0 + 1, bar[t0, 3])
    s = table["spot"]
    strikes = table["levels"]
    c = s[1:]
    before = s[:-1]
    h = bar[times[:, None] - np.arange(5), 1].max(axis=1)
    low = bar[times[:, None] - np.arange(5), 2].min(axis=1)
    z = {}
    exposure = table["calls"].sum(1) + table["puts"].sum(1)
    for key, side, label in [("calls", 1, "call"), ("puts", -1, "put")]:
        m = table[key]
        # Largest strike on the watch side, or blank if none.
        ok = side * (strikes[None, :] - before[:, None]) > 0
        ix = (m[:-1] * ok).argmax(1)
        row = np.arange(len(times))
        was = m[row, ix]
        exists = ok[row, ix] & (was > 0.0)
        anchor = strikes[ix]
        delta = (c - anchor) / (c * 0.0015)
        prox = np.exp(-0.5 * ((before - anchor) / (0.0025 * before)) ** 2)
        touch = side * ((h if side == 1 else low) - anchor) >= -0.0003 * anchor
        peak = was / m[:-1].sum(1)
        repriced = m[row + 1, ix]
        # Signed price offsets come from the market location, never assumed dealer side.
        z[label + "_wall"] = np.where(exists, anchor, 0.0)
        z[label + "_peak"] = np.where(exists, peak, 0.0)
        z[label + "_reaction"] = np.where(touch & exists, np.tanh(delta), 0.0)
        z[label + "_shift"] = np.where(
            exists, np.clip(np.log((repriced + 0.001) / (was + 0.001)), -2, 2) * prox, 0.0
        )
        z[label + "_balance"] = np.where(exists, prox * peak * np.tanh(delta), 0.0)
        z[label + "_near"] = np.where(exists, prox * peak, 0.0)
        oi = table["oi_" + label]
        oi_peak = (oi[None, :] * ok).argmax(1)
        raw = strikes[oi_peak]
        valid = ok[row, oi_peak] & (oi[oi_peak] > 0)
        oi_touch = side * ((h if side == 1 else low) - raw) >= -0.0003 * raw
        z[label + "_raw"] = np.where(valid & oi_touch, np.tanh((c - raw) / (0.0015 * c)), 0.0)
    impulse = np.tanh((c - before) / (0.0015 * c))
    imbalance = (table["calls"].sum(1) - table["puts"].sum(1)) / exposure
    z["share0"] = table["zero"][1:] / exposure[1:]
    z["imbalance"] = imbalance[1:]
    z["repricing"] = np.diff(imbalance)
    z["new_oi"] = (table["delta_call"][1:] - table["delta_put"][1:]) / exposure[1:]
    z["short_dated_impulse"] = z["share0"] * impulse
    z["tilt_impulse"] = imbalance[1:] * impulse
    for step in (1, 5):
        above = step * (np.floor(before / step) + 1.0)
        below = step * (np.ceil(before / step) - 1.0)
        z["grid_hi" + str(step)] = np.where(
            h >= above * 0.9997, np.tanh((c - above) / (0.0015 * c)), 0.0
        )
        z["grid_lo" + str(step)] = np.where(
            low <= below * 1.0003, np.tanh((c - below) / (0.0015 * c)), 0.0
        )
    if not all(np.isfinite(a).all() for a in z.values()):
        raise ValueError("bad map")
    return z


def build(data, archive, lag=1):
    files = [archive / f for f in INPUTS]
    days = full_sessions("2014-01-02", pd.Timestamp(str(data["dates"][-1])).strftime("%Y-%m-%d"))
    index = {int(day): j for j, day in enumerate(data["dates"])}
    shape = (len(index), len(TIMES))
    result = {"has": np.zeros(shape, dtype=bool), "asof": np.zeros(len(index), np.int32)}
    for day, recent, older in lagged(files, days, lag):
        d = index.get(int(day.replace("-", "")))
        if d is None or not np.isfinite(data["prev"][d]):
            continue
        surf = Surface.prepare(day, data["prev"][d], recent, older)
        if surf is None:
            continue
        x = state(surf, data["bars"][d])
        result["asof"][d] = int(surf.asof.replace("-", ""))
        result["has"][d] = np.logical_and.accumulate(data["valid"][d])[TIMES]
        for name, v in x.items():
            if name not in result:
                result[name] = np.zeros(shape, np.float32)
            result[name][d] = np.where(result["has"][d], v, 0.0)
    if (result["asof"] >= data["dates"]).any():
        raise ValueError("noncausal option book")
    return result


def augment(panel, opt, level="gamma"):
    """Raw strike-grid -> lagged OI -> unsigned gamma. Hold the fallback branch fixed."""
    if not np.array_equal(panel.times, TIMES):
        raise ValueError("options use fixed 5m clock")
    if level not in ("grid", "oi", "gamma"):
        raise ValueError(level)
    names = ["has"] + [key for key in opt if key.startswith("grid_")]
    if level in ("oi", "gamma"):
        names += ["call_raw", "put_raw"]
    if level == "gamma":
        names += [key for key in opt if key not in names + ["call_wall", "put_wall", "asof"]]
    new = {"opt_" + k: opt[k].astype(np.float32) for k in names}
    groups = {k: list(v) for k, v in panel.groups.items()}
    groups["joint"].extend(new)
    return replace(panel, features={**panel.features, **new}, groups=groups)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--lag", type=int, default=1)
    args = p.parse_args()
    data = load(args.folder / "all.npz")
    out = build(data, args.archive, args.lag)
    np.savez(args.folder / f"options{args.lag}.npz", **out)
    coverage = pd.DataFrame(dict(date=data["dates"], asof=out["asof"], count=out["has"].sum(1)))
    coverage.to_csv(args.folder / f"option_days{args.lag}.csv", index=False)
    print(coverage.groupby(coverage.date // 10000)["count"].agg(["sum", lambda z: (z > 0).sum()]))
    for f in INPUTS:
        print(f, digest(args.archive / f))
