"""Single exploratory market-direction prior. See docs/m13-prior-plan.md."""

import numpy as np
import pandas as pd

from .m2_sim import USD
from .m13_grid import FEATURES

TERMS = ["intercept", *FEATURES]
PENALTY = 625.0
OVERLAP = 4


def _design(panel, start, stop):
    if not panel.columns.is_unique:
        raise ValueError("Duplicate columns")
    days = pd.to_datetime(panel.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    if np.isnat(days).any() or (days < start).any() or (days >= stop).any():
        raise ValueError("Rows outside the designated calendar window")
    values = panel[list(FEATURES)].to_numpy(float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise ValueError("Invalid market observations")
    return days, np.column_stack((np.ones(len(panel)), values))


def _probability(value):
    return np.exp(-np.logaddexp(0, -value))


def _logistic(x, y, weight):
    """Penalize all coefficients. Keep the overlap discount in the loss scale."""
    beta = np.zeros(x.shape[1])
    penalty = PENALTY * np.eye(len(beta))
    for _ in range(30):
        p = _probability(x @ beta)
        grad = x.T @ (weight * (p - y)) + PENALTY * beta
        if np.max(abs(grad)) < 1e-9:
            return beta
        hessian = x.T @ ((weight * p * (1 - p))[:, None] * x) + penalty
        beta -= np.linalg.solve(hessian, grad)
    raise ArithmeticError("Direction prior did not converge")


def fit(grid, *, year):
    """Estimate the market-long share from only the supplied historical grid."""
    year = int(year)
    cutoff = np.datetime64(f"{year - 1}-10-01")
    days, x = _design(grid, np.datetime64("2020-01-01"), cutoff)
    net = grid[["n_long_net", "n_short_net"]].to_numpy(float, na_value=np.nan)
    pts = grid.pts.to_numpy(float, na_value=np.nan)
    if (
        not len(days)
        or grid.duplicated(["date", "trigger"]).any()
        or np.isinf(net).any()
        or not np.isfinite(pts).all()
        or (pts < 8).any()
        or (pts > 20).any()
        or (pts % 0.25).any()
    ):
        raise ValueError("Invalid historical training grid")
    known = np.isfinite(net).all(axis=1)
    difference = net[:, 0] - net[:, 1]
    take = known & (difference != 0)
    weight = abs(difference[take]) / (2 * USD * pts[take] * OVERLAP)
    beta = _logistic(x[take], difference[take] > 0, weight)
    return dict(
        year=year,
        cutoff=str(cutoff),
        first=str(days.min()),
        latest=str(days.max()),
        input_n=len(days),
        n=int(take.sum()),
        days=len(np.unique(days)),
        months=len(np.unique(days.astype("datetime64[M]"))),
        unresolved=int((~known).sum()),
        ties=int((known & ~take).sum()),
        weight=float(weight.sum()),
        features=TERMS.copy(),
        coef=beta.tolist(),
        penalty=PENALTY,
        overlap=OVERLAP,
    )


def predict(events, record):
    """Blend in market coordinates on every event without changing its approval."""
    year = int(record["year"])
    if (
        record["features"] != TERMS
        or record["cutoff"] != f"{year - 1}-10-01"
        or record["latest"] >= record["cutoff"]
    ):
        raise ValueError("Inconsistent prior provenance")
    start = np.datetime64(f"{year}-01-01")
    _, x = _design(events, start, np.datetime64(f"{year + 1}-01-01"))
    beta = np.asarray(record["coef"], dtype=float)
    side = events.best_side.to_numpy()
    d = events.d.to_numpy()
    p = events.p_follow.to_numpy(float, na_value=np.nan)
    if (
        beta.shape != (len(TERMS),)
        or not np.isfinite(beta).all()
        or not np.isin(side, (-1, 1)).all()
        or not np.isin(d, (-1, 1)).all()
        or not np.isfinite(p).all()
        or (p < 0).any()
        or (p > 1).any()
    ):
        raise ValueError("Invalid side or prior")
    prior = _probability(x @ beta)
    blend = (prior + np.where(d == 1, p, 1 - p)) / 2
    chosen = np.where(blend == 0.5, side, np.sign(blend - 0.5))
    return pd.DataFrame(
        dict(prior_long=prior, blend_long=blend, prior_side=chosen.astype(np.int8)),
        index=events.index,
    )
