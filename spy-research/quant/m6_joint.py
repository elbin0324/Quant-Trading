"""Joint Model 6B estimates of net MES dollars once a plan actually triggers."""

from datetime import date

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from .m6_exit import PLANS

REACTION = ("r_move", "r_pressure", "r_efficiency")
CONTEXT = ("x_approach_eff", "x_strength", "x_vol_relative", "x_compression")
ORIENTATION = np.array([1 if p in ("break", "retest") else -1 for p in PLANS])
SHARED, DEVIATION = 12_000.0, 36_000.0
HALF_LIFE, RETAIN = 730, 0.5


def _design(frame, rows, weights):
    """Use prior moments only, one column at a time to limit peak memory."""
    cols = sorted(k for k in frame if k.startswith(("x_", "r_")))
    if not cols:
        raise ValueError("No contact or reaction predictors")
    ix = {k: j for j, k in enumerate(cols)}
    pairs = [(ix[r], ix[x]) for r in REACTION for x in CONTEXT if r in ix and x in ix]
    z = np.empty((len(rows), len(cols) + len(pairs)), order="F")
    mass = weights.sum()
    for j, name in enumerate(cols):
        a = frame[name].to_numpy(float, na_value=np.nan)[rows]
        if not np.isfinite(a).all():
            raise ValueError(f"Nonfinite feature {name}")
        train = a[: len(weights)]
        a -= (weights @ train) / mass
        scale = np.sqrt((weights @ (train * train)) / mass)
        np.clip(a / max(scale, 1e-8), -4, 4, out=z[:, j])
    for j, (r, x) in enumerate(pairs, len(cols)):
        z[:, j] = z[:, r] * z[:, x]
    return z


def _solve(z, y, w, sizes):
    """Build the exact shared and plan-specific normal equations by blocks."""
    width = z.shape[1]
    common = slice(0, width)
    gram = np.eye((1 + len(PLANS)) * width) * DEVIATION
    gram[common, common] = SHARED * np.eye(width)
    rhs = np.zeros(len(gram))
    means = np.zeros(len(PLANS))
    centers = np.zeros((len(PLANS), width))
    start = 0
    for j, count in enumerate(sizes):
        if not count:
            continue
        take = slice(start, start + count)
        start += count
        weight = w[take]
        mass = weight.sum()
        means[j] = weight @ y[take] / mass
        centers[j] = weight @ z[take] / mass
        block = z[take] - centers[j]
        target = ORIENTATION[j] * (y[take] - means[j])
        cross = block.T @ (weight[:, None] * block)
        specific = slice((j + 1) * width, (j + 2) * width)
        gram[common, common] += cross
        gram[specific, specific] += cross
        gram[specific, common] = gram[common, specific] = cross
        rhs[specific] = block.T @ (weight * target)
        rhs[common] += rhs[specific]
    beta = np.linalg.solve(gram, rhs).reshape(len(PLANS) + 1, width)
    return means, centers, beta[0] + beta[1:]


def forecast(frame, cutoff):
    """Score date >= cutoff in input order, using only earlier resolved rows."""
    if not frame.columns.is_unique:
        raise ValueError("Duplicate columns")
    boundary = np.datetime64(date.fromisoformat(cutoff))
    days = frame.date.to_numpy("datetime64[D]")
    plans = pd.Categorical(frame.plan, categories=PLANS).codes
    if np.isnat(days).any() or (plans < 0).any():
        raise ValueError("Invalid session date or plan")
    test = np.flatnonzero(days >= boundary)
    if not len(test):
        return np.empty(0)
    # Group earlier rows by plan for the block solve. Never inspect test labels.
    train = np.flatnonzero(days < boundary)
    train = train[np.argsort(plans[train], kind="stable")]
    y = frame.y.iloc[train].to_numpy(float, na_value=np.nan)
    if np.isinf(y).any():
        raise ValueError("Infinite historical outcome")
    known = ~np.isnan(y)
    train, y = train[known], y[known]
    sizes = np.bincount(plans[train], minlength=len(PLANS))
    if (sizes[plans[test]] == 0).any():
        raise ValueError("No prior resolved outcomes for a requested plan")
    weights = np.exp2((days[train] - boundary).astype(int) / HALF_LIFE)
    with threadpool_limits(limits=1, user_api="blas"):
        z = _design(frame, np.r_[train, test], weights)
        means, centers, slopes = _solve(z[: len(train)], y, weights, sizes)
        current = z[len(train) :]
        out = np.empty(len(test))
        for j in np.unique(plans[test]):
            use = plans[test] == j
            delta = (current[use] - centers[j]) @ slopes[j]
            out[use] = means[j] + RETAIN * ORIENTATION[j] * delta
    if not np.isfinite(out).all():
        raise ArithmeticError("Nonfinite trigger forecast")
    return out
