"""Half-yearly fitting with a strictly historical second stage and local-only estimators."""

import json
import pickle

import numpy as np
import pandas as pd

from . import m6_learn as ml
from .m4_freeze import digest
from .m5_panel import dump, write_table
from .m6_exit import PLANS
from .m6_panel import OUT, STORE, read

KEY = ["date", "s"]
FOLDS = [f"{year}-{half}-01" for year in range(2020, 2027) for half in ("01", "07")][1:]
EV = ["ev_" + plan for plan in PLANS]
NONFILLS = ("cancel", "skip", "unresolved")
FEE = 3.72
PRIVATE = STORE / "models"


def inputs(a):
    if not a[KEY].equals(a.sort_values(KEY)[KEY]) or a.duplicated(KEY).any():
        raise ValueError("Expected unique chronological first contacts")
    # Hold age is undefined while the observed price is still in the zone.
    cols = sorted(k for k in a if k.startswith("x_") and k != "x_hold_age")
    x = a[KEY + cols].copy()
    if not np.isfinite(x[cols].to_numpy(dtype=float)).all():
        raise ValueError("Nonfinite predictors")
    return x


def outcomes(a):
    net = {}
    for name in PLANS:
        reason = a[name + "_reason"]
        gross = a[name + "_gross"].to_numpy(dtype=float)
        if not np.array_equal(np.isnan(gross), reason == "unresolved"):
            raise ValueError("Unresolved outcome mismatch")
        net[name] = np.round(gross - np.where(reason.isin(NONFILLS), 0.0, FEE), 2)
    return pd.DataFrame(net, index=a.index)


def load(q):
    # Load only private artifacts created here and checked against the local fit manifest.
    path = PRIVATE / (q + ".pkl")
    meta = json.loads((OUT / "fits" / (q + ".json")).read_bytes())
    if meta["asof"] != q or meta["pickle_sha256"] != digest(path):
        raise ValueError("Changed local estimator")
    return pickle.loads(path.read_bytes()), meta["calibration"]


def train(years):
    if tuple(years) not in (tuple(range(2020, 2025)), (2025, 2026)):
        raise ValueError("Use development or final years")
    first, last = min(years), max(years)
    a = read("events", range(2020, last + 1))
    x, y = inputs(a), outcomes(a)
    del a
    PRIVATE.mkdir(parents=True, exist_ok=True)
    prior = []
    if first == 2025:
        prior.append(read("pred", range(2020, 2025))[KEY + ["asof"] + ml.RAW])
    for year in years:
        chunks = []
        for q in [d for d in FOLDS if d.startswith(str(year))]:
            until = q[:5] + "07-01" if q.endswith("01-01") else f"{year + 1}-01-01"
            i, j = x.date.searchsorted([q, until])
            fold = x.iloc[i:j]
            if fold.empty or fold.date.min() < q or fold.date.max() >= until:
                raise ValueError("Fold")
            model = ml.fit(x.iloc[:i], y.iloc[:i], q)
            cal = None
            if prior:
                past = pd.concat(prior, ignore_index=True)
                b = x.date.searchsorted(FOLDS[0])
                if not past[KEY].equals(x.iloc[b:i][KEY].reset_index(drop=True)):
                    raise ValueError("Prior OOF rows do not align with outcomes")
                cal = ml.calibrate(past, y.iloc[b:i].reset_index(drop=True), q)
            state = pickle.dumps(model, protocol=5)
            path = PRIVATE / (q + ".pkl")
            meta = {
                k: model[k] for k in ("asof", "trained_through", "n_train", "plans", "features")
            }
            path.write_bytes(state)
            dump(
                OUT / "fits" / (q + ".json"),
                dict(**meta, calibration=cal, pickle_sha256=digest(path)),
            )
            model, cal = load(q)
            values = ml.raw(model, fold)
            base = pd.concat([fold[KEY].assign(asof=q), values], axis=1)
            prior.append(base)
            ev = (
                ml.predict(cal, base).add_prefix("ev_")
                if cal
                else pd.DataFrame(np.nan, index=fold.index, columns=EV)
            )
            chunks.append(pd.concat([base, ev, y.iloc[i:j].add_prefix("y_")], axis=1))
            print("Scored", q, "on", j - i, "contacts after training on", i, flush=True)
        write_table(STORE / f"{year}-pred.parquet", pd.concat(chunks, ignore_index=True))
