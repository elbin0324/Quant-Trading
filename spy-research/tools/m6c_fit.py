"""Fit the shared trigger regression to gross return in units of planned risk."""

from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from quant import m6_joint as joint
from quant.m4_freeze import digest
from quant.m5_panel import dump, write_table
from quant.m6_exit import PLANS
from quant.m6_panel import read
from quant.m6_study import check
from quant.m6_train import KEY, inputs
from tools.m6_joint_run import INDEX, table

OUT = Path("artifacts/model6c")
STORE = Path("artifacts/m6c_private")
YEARS = range(2021, 2027)


def training_rows(year):
    events = read("events", [year])
    offers = table(year, "offers")
    keys = pd.MultiIndex.from_frame(events[KEY])
    i = keys.get_indexer(pd.MultiIndex.from_frame(offers[KEY]))
    j = offers.plan.map(PLANS.index).to_numpy()
    triggers = events[[p + "_trigger_s" for p in PLANS]].to_numpy()
    if (
        (i < 0).any()
        or len(offers) != np.isfinite(triggers).sum()
        or not np.array_equal(triggers[i, j], offers.trigger)
    ):
        raise ValueError("Incorrect trigger grid")
    gross = events[[p + "_gross" for p in PLANS]].to_numpy()[i, j]
    unresolved = events[[p + "_reason" for p in PLANS]].to_numpy()[i, j] == "unresolved"
    if not np.array_equal(np.isnan(gross), unresolved):
        raise ValueError("Unexplained training gap")
    offers["y"] = gross / (5 * events.pts.to_numpy()[i])
    x = inputs(events).drop(columns=KEY).iloc[i].reset_index(drop=True)
    return pd.concat([offers.drop(columns="trigger_mark"), x], axis=1)


def fit(history, cutoff):
    """No calibration or scoring rows can enter this function."""
    if history.empty or not (history.date < cutoff).all():
        raise ValueError("History crosses the fitting boundary")
    train = history[history.y.notna()].copy()
    j = pd.Categorical(train.plan, categories=PLANS).codes
    if (j < 0).any() or not np.isfinite(train.y).all():
        raise ValueError("Unknown plan or bad target")
    sizes = np.bincount(j, minlength=len(PLANS))
    if not sizes.all():
        raise ValueError("All six plans need prior history")
    order = np.argsort(j, kind="stable")
    days = train.date.to_numpy("datetime64[D]")[order]
    w = np.exp2((days - np.datetime64(cutoff)).astype(int) / joint.HALF_LIFE)
    names = sorted(k for k in train if k.startswith(("x_", "r_")))
    pairs = [(names.index(r), names.index(x)) for r in joint.REACTION for x in joint.CONTEXT]
    z = np.empty((len(order), len(names) + len(pairs)), order="F")
    loc, scale = [], []
    for k, name in enumerate(names):
        col = train[name].to_numpy(float)[order]
        loc.append(float(w @ col / w.sum()))
        col -= loc[-1]
        scale.append(max(1e-8, float(np.sqrt((w @ (col * col)) / w.sum()))))
        np.clip(col / scale[-1], -4, 4, out=z[:, k])
    for k, (a, b) in enumerate(pairs, len(names)):
        z[:, k] = z[:, a] * z[:, b]
    prior, center, slopes = joint._solve(z, train.y.to_numpy()[order], w, sizes)
    coef = joint.RETAIN * joint.ORIENTATION[:, None] * slopes
    model = dict(
        cutoff=cutoff,
        latest=train.date.max(),
        training=len(train),
        unresolved=len(history) - len(train),
        features=names,
        pairs=pairs,
        mean=loc,
        scale=scale,
        plans={
            p: dict(
                n=int(sizes[i]),
                intercept=float(prior[i] - center[i] @ coef[i]),
                coef=coef[i].tolist(),
            )
            for i, p in enumerate(PLANS)
        },
    )
    return model


def score(model, inputs):
    z = inputs[model["features"]].to_numpy(float)
    if not np.isfinite(z).all() or not inputs.plan.isin(PLANS).all():
        raise ValueError("Bad model input")
    z = np.clip((z - model["mean"]) / model["scale"], -4, 4)
    x = np.column_stack([z, *[z[:, i] * z[:, j] for i, j in model["pairs"]]])
    out = np.empty(len(inputs))
    for p, u in model["plans"].items():
        i = inputs.plan.to_numpy() == p
        out[i] = u["intercept"] + x[i] @ u["coef"]
    return out


def run():
    check()
    STORE.mkdir(parents=True, exist_ok=True)
    frame = pd.concat([training_rows(y) for y in range(2020, 2027)], ignore_index=True)
    if not frame.date.is_monotonic_increasing:
        raise ValueError("Chronology")
    for year in YEARS:
        cutoff = f"{year - 1}-10-01"
        i, j = frame.date.searchsorted([cutoff, f"{year + 1}-01-01"])
        model = fit(frame.iloc[:i], cutoff)
        signals = frame.iloc[i:j].drop(columns="y")
        scores = score(model, signals)
        test = frame.iloc[:j].copy()
        test.loc[i:, "y"] = np.nan
        reference = joint.forecast(test, cutoff)
        del test
        np.testing.assert_allclose(scores, reference, rtol=0, atol=1e-10)
        offer = signals[INDEX].copy()
        offer["score"] = scores
        path = STORE / f"{year}.parquet"
        write_table(path, offer)
        model.update(
            scored=len(scores),
            scores_sha256=digest(path),
            max_abs_error=float(np.max(abs(scores - reference))),
        )
        dump(OUT / "fits" / f"{year}.json", model)
        print(year, model["training"], len(scores), model["max_abs_error"], flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
