"""Forecast each complete plan's net MES dollars at the common first touch."""

from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import nnls
from sklearn.ensemble import ExtraTreesRegressor
from threadpoolctl import threadpool_limits

PLANS = ("touch", "delay", "reject", "sweep", "break", "retest")
RAW = [f"{method}_{plan}" for method in ("mean", "ridge", "trees") for plan in PLANS]
HALF_LIFE = 730
RIDGE = 1_000.0
CALIBRATION = 3_600.0


def _dates(values):
    days = values.to_numpy("datetime64[D]")
    if np.isnat(days).any() or not np.array_equal(days.astype(str), values.to_numpy()):
        raise ValueError("Expected ISO session dates")
    return days


def _history(frame, truth, asof):
    """Check the fitting boundary before either stage can read outcomes."""
    if frame.empty or not frame.index.equals(truth.index):
        raise ValueError("Expected nonempty aligned rows and outcomes")
    if not frame.columns.is_unique or not truth.columns.is_unique:
        raise ValueError("Duplicate columns")
    cutoff = np.datetime64(date.fromisoformat(asof))
    days = _dates(frame.date)
    seconds = frame.s.to_numpy(float)
    if (
        (days >= cutoff).any()
        or not np.isfinite(seconds).all()
        or ((seconds < 0) | (seconds >= 82800) | (seconds % 1 != 0)).any()
        or (np.diff(86400 * days.astype(int) + seconds) <= 0).any()
    ):
        raise ValueError("Expected unique chronological contacts strictly before asof")
    y = truth[list(PLANS)].to_numpy(float)
    if np.isinf(y).any() or np.isnan(y).all(axis=0).any():
        raise ValueError("Expected finite net dollars for resolved actions in every plan")
    # The count of subsequent touches never affects a contact's weight.
    w = np.exp2((days - cutoff).astype(int) / HALF_LIFE)
    plans = {}
    for plan, labels in zip(PLANS, y.T, strict=True):
        valid = np.isfinite(labels)
        plans[plan] = dict(n_train=int(valid.sum()), trained_through=str(days[valid][-1]))
    info = dict(asof=asof, trained_through=str(days[-1]), n_train=len(days), plans=plans)
    return info, w, y


def _values(frame, columns):
    x = frame[columns].to_numpy(float)
    if not len(columns) or not np.isfinite(x).all():
        raise ValueError("Expected finite predictors")
    return x


def _fit_group(x, y, w, indices):
    """Share tree splits only among plans with the same observed labels."""
    mean = np.average(x, weights=w, axis=0)
    x -= mean
    scale = np.maximum(np.sqrt(np.einsum("i,ij,ij->j", w, x, x) / w.sum()), 1e-8)
    x /= scale
    np.clip(x, -4, 4, out=x)
    center = np.average(x, weights=w, axis=0)
    x -= center
    base = np.average(y, weights=w, axis=0)
    gram = x.T @ (x * w[:, None]) + RIDGE * np.eye(x.shape[1])
    coef = np.linalg.solve(gram, x.T @ ((y - base) * w[:, None]))
    trees = ExtraTreesRegressor(
        n_estimators=48,
        max_depth=5,
        max_features=0.1,
        min_samples_leaf=max(80, len(x) // 200),
        bootstrap=False,
        random_state=606,
        n_jobs=1,
    ).fit(x, y.ravel() if len(indices) == 1 else y, sample_weight=w)
    return dict(
        indices=indices, mean=mean, scale=scale, center=center, base=base, coef=coef, trees=trees
    )


def fit(X, y, asof):
    """Fit on earlier contacts. Zero includes no entry. NaN means unresolved."""
    model, w, labels = _history(X, y, asof)
    features = sorted(k for k in X if k.startswith("x_"))
    x = _values(X, features)
    groups = {}
    for j, valid in enumerate(np.isfinite(labels).T):
        groups.setdefault(valid.tobytes(), []).append(j)
    model.update(features=features, groups=[])
    with threadpool_limits(limits=1):
        for indices in groups.values():
            take = np.isfinite(labels[:, indices[0]])
            group = _fit_group(x[take], labels[take][:, indices], w[take], indices)
            model["groups"].append(group)
    return model


def raw(model, X):
    """Score the baseline, linear and nonlinear models from touch predictors only."""
    if model["trained_through"] >= model["asof"] or (
        "date" in X and (_dates(X.date) < np.datetime64(model["asof"])).any()
    ):
        raise ValueError("Nonhistorical model")
    x = _values(X, model["features"])
    values = np.empty((3, len(x), len(PLANS)))
    for g in model["groups"]:
        ix = g["indices"]
        z = np.clip((x - g["mean"]) / g["scale"], -4, 4) - g["center"]
        values[0][:, ix] = g["base"]
        values[1][:, ix] = g["base"] + np.einsum("ij,jk->ik", z, g["coef"])
        if len(z):
            values[2][:, ix] = g["trees"].predict(z).reshape(len(x), len(ix))
    return pd.DataFrame(np.hstack(values), columns=RAW, index=X.index)


def _blend(x, y, w):
    """Least squares on the two deviations with beta >= 0 and sum(beta) <= 1."""
    root = np.sqrt(w)
    a = np.vstack([x * root[:, None], np.sqrt(CALIBRATION) * np.eye(2)])
    b = np.r_[y * root, 0.0, 0.0]
    beta, _ = nnls(a, b)
    if beta.sum() > 1:
        # The constrained optimum lies on the line between the two pure models.
        delta = a[:, 0] - a[:, 1]
        share = np.clip((delta @ (b - a[:, 1])) / (delta @ delta), 0, 1)
        beta = np.array([share, 1 - share])
    return beta.tolist()


def calibrate(past, truth, asof):
    """Use only earlier held-out forecasts, centered at their own fold's means."""
    calibration, w, labels = _history(past, truth, asof)
    if (_dates(past["asof"]) > _dates(past.date)).any():
        raise ValueError("Forecast made after contact")
    mean, linear, trees = np.split(_values(past, RAW), 3, axis=1)
    for j, plan in enumerate(PLANS):
        take = np.isfinite(labels[:, j])
        x = np.column_stack((linear[:, j], trees[:, j])) - mean[:, [j]]
        y = labels[:, j] - mean[:, j]
        calibration["plans"][plan]["beta"] = _blend(x[take], y[take], w[take])
    return calibration


def predict(calibration, rawframe):
    """Return calibrated net USD by plan. The account compares these to zero."""
    if calibration["trained_through"] >= calibration["asof"] or (
        "date" in rawframe and (_dates(rawframe.date) < np.datetime64(calibration["asof"])).any()
    ):
        raise ValueError("Nonhistorical calibration")
    beta = np.asarray([calibration["plans"][plan]["beta"] for plan in PLANS])
    if not np.isfinite(beta).all() or (beta < 0).any() or (beta.sum(axis=1) > 1).any():
        raise ValueError("Invalid calibration weights")
    mean, linear, trees = np.split(_values(rawframe, RAW), 3, axis=1)
    scores = mean + beta[:, 0] * (linear - mean) + beta[:, 1] * (trees - mean)
    return pd.DataFrame(scores, columns=PLANS, index=rawframe.index)
