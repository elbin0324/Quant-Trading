"""Development-only paired feature ablations. See docs/m5-ablation-plan.md."""

import json
import sys

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge

from quant import m5_revision, m5_train
from quant.m5_panel import KEYS, read_table

BLOCKS = ("history", "encounter", "activity", "external")
SPECS = ("core", "full", *("omit_" + k for k in BLOCKS))
METHODS = ("ridge", "trees")
NAMES = [m + "_" + s for m in METHODS for s in SPECS]


def group(k):
    if k in (
        "s",
        "minutes",
        "pts",
        "x_side",
        "x_direction",
        "x_is_break",
        "x_is_retest",
        "x_is_reject",
        "x_cash",
        "x_minute",
        "x_atr",
    ):
        return "core"
    if not k.startswith("x_"):
        raise ValueError("Unexpected input")
    if k.startswith("x_mem_"):
        return "history"
    if k in ("x_ctx_opt_call_dist", "x_ctx_opt_put_dist"):
        return "encounter"
    if k.startswith(
        ("x_market_", "x_flow_", "x_ctx_opt_", "x_ctx_vix_", "x_ctx_nq_", "x_ctx_rty_")
    ):
        return "external"
    if k.startswith(("x_ctx_vol_", "x_ctx_es_", "x_move_", "x_vol_", "x_partial_")) or k in (
        "x_wick",
        "x_body",
        "x_candle_range",
        "x_range5",
        "x_compression",
        "x_efficiency",
        "x_pressure_30",
        "x_approach_vol",
        "x_reaction_vol",
        "x_approach_vol_known",
        "x_reaction_vol_known",
    ):
        return "activity"
    return "encounter"


def groups(frame):
    names = ["s", "minutes", "pts", *sorted(k for k in frame if k.startswith("x_"))]
    return {g: [k for k in names if group(k) == g] for g in ("core", *BLOCKS)}


def split_features(raw, w):
    a = raw[: len(w)]
    mu = np.average(a, weights=w, axis=0)
    scale = np.sqrt(np.average((a - mu) ** 2, weights=w, axis=0))
    return np.clip((raw - mu) / np.maximum(scale, 0.2), -4, 4)


def forecast(a, b, y, w):
    if not (len(a) == len(y) == len(w)):
        raise ValueError("Inputs and training rows differ")
    model = Ridge(alpha=400, solver="cholesky").fit(a, y, sample_weight=w)
    linear = model.predict(b)
    learner = ExtraTreesRegressor(
        n_estimators=48,
        max_depth=5,
        min_samples_leaf=150,
        max_features=0.25,
        random_state=517,
        n_jobs=3,
    )
    learner.fit(a.astype("float32"), y - model.predict(a), sample_weight=w)
    return linear, linear + 0.5 * learner.predict(b.astype("float32"))


def fold(frame, q, until, features):
    train = m5_train.before(frame, q)
    valid = m5_train.between(frame, q, until)
    if not (
        len(train)
        and len(valid)
        and train.date.max() < q <= valid.date.min() <= valid.date.max() < until <= "2024-01-01"
    ):
        raise ValueError("Fold boundaries invalid")
    w = m5_revision.weights(train, 730)
    y = np.clip(
        m5_train.contrast(m5_train.target(train))
        * train.x_side.to_numpy()
        / (5 * train.pts.to_numpy()),
        -3,
        3,
    )
    names = sum(features.values(), [])
    raw = frame.iloc[: len(train) + len(valid)][names].to_numpy(float)
    z = split_features(raw, w)
    scale = valid.x_side.to_numpy() * 5 * valid.pts.to_numpy()
    predictions = {}
    for spec in SPECS:
        cols = [
            i
            for i, k in enumerate(names)
            if (group(k) == "core" if spec == "core" else "omit_" + group(k) != spec)
        ]
        a, b = np.split(z[:, cols], [len(w)])
        for m, estimate in zip(METHODS, forecast(a, b, y, w), strict=True):
            predictions[m + "_" + spec] = estimate * scale
    return np.column_stack([predictions[k] for k in NAMES])


def effects(errors, months):
    # Average every comparison over the same number of pairs for each resample.
    names = []
    diffs = []

    def add(baseline, other):
        names.append(baseline + " minus " + other)
        diffs.append(errors[:, NAMES.index(baseline)] - errors[:, NAMES.index(other)])

    for m in METHODS:
        for s in SPECS:
            if s != "full":
                add(m + "_" + s, m + "_full")
    for s in SPECS:
        add("ridge_" + s, "trees_" + s)
    values = np.column_stack(diffs)
    unique, ix, size = np.unique(months, return_inverse=True, return_counts=True)
    sums = np.zeros((len(unique), len(names)))
    np.add.at(sums, ix, values)
    idx = np.random.default_rng(518).integers(len(unique), size=(5000, len(unique)))
    means = values.mean(axis=0)
    boots = sums[idx].sum(axis=1) / size[idx].sum(axis=1)[:, None]
    bounds = np.quantile(boots, [0.025, 0.975], axis=0)
    se = boots.std(axis=0, ddof=1)
    t = (boots - means) / np.where(se == 0, 1, se)
    crit = np.quantile(np.abs(t).max(axis=1), 0.95)
    return {
        k: dict(
            delta=float(means[i]),
            pointwise=bounds[:, i].tolist(),
            simultaneous=[float(means[i] - crit * se[i]), float(means[i] + crit * se[i])],
        )
        for i, k in enumerate(names)
    }


def metrics(scores, d, risk):
    results = {}
    for name, values in zip([*NAMES, "zero"], [*scores.T, np.zeros(len(d))], strict=True):
        errors = (values - d) ** 2
        results[name] = dict(
            mse=float(errors.mean()),
            risk_mse=float((errors / risk**2).mean()),
            accuracy=float(0.5 + 0.5 * np.sign(values * d).mean()),
            signed=float((np.sign(values) * d).mean()),
        )
    return dict(n=len(d), models=results)


def run():
    frame = read_table("events", 2023)
    if (
        not frame.date.between("2020-01-01", "2023-12-31").all()
        or not frame[KEYS].equals(frame.sort_values(KEYS)[KEYS])
        or not frame.x_side.eq(frame.side).all()
    ):
        raise ValueError("Unexpected side, dates or order")
    frame = frame.loc[m5_train.paired(frame)].reset_index(drop=True)
    features = groups(frame)
    dates = m5_train.periods(2023)[1:] + ["2024-01-01"]
    runs = []
    for q, until in zip(dates, dates[1:]):
        runs.append(fold(frame, q, until, features))
        print(q, runs[-1].shape, file=sys.stderr, flush=True)
    a = frame[frame.date >= "2021-01-01"]
    scores = np.vstack(runs)
    d = m5_train.contrast(m5_train.target(a))
    risk = a.pts.to_numpy() * 5
    if scores.shape != (len(d), 12) or not np.isfinite(scores).all():
        raise ValueError("Incomplete forecasts")
    history = a.x_mem_count.to_numpy() > 0
    groups_by_time = {
        str(year): a.date.str.startswith(str(year)).to_numpy() for year in range(2021, 2024)
    }
    masks = dict(all=np.ones(len(a), bool), history=history, fresh=~history, **groups_by_time)
    coverage = {
        k: int((a[k] > 0).sum())
        for k in (
            "x_mem_count",
            "x_ctx_opt_present",
            "x_ctx_vix_active",
            "x_ctx_vol_known",
            "x_flow_known",
            "x_ctx_nq_active",
            "x_ctx_rty_active",
        )
    }
    return dict(
        features=features,
        coverage=coverage,
        effects=effects((scores - d[:, None]) ** 2, a.date.str[:7].to_numpy()),
        splits={key: metrics(scores[mask], d[mask], risk[mask]) for key, mask in masks.items()},
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
