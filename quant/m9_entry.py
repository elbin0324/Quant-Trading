"""Predict the gross dollars of an already specified two-contract strategy."""

import numpy as np
import pandas as pd

from .m2_sim import COST
from .m9_adapt import MIN_MONTHS, _forest, _ridge

PAIR_COST = 2 * COST


def entry(X, y, dates):
    """Score every candidate from prior years of resolved, out-of-sample exit payoffs.

    X ends at the entry trigger. y is ordinary gross on the whole pair, not
    dollars per contract. Missing outcomes never contribute to training.
    """
    if (
        not X.index.equals(y.index)
        or not X.index.equals(dates.index)
        or not X.columns.is_unique
        or not len(X.columns)
        or y.ndim != 1
    ):
        raise ValueError("Misaligned entry features, payoffs or dates")
    x = X.to_numpy(float, na_value=np.nan)
    gross = y.to_numpy(float, na_value=np.nan)
    day = pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    if (
        not np.isfinite(x).all()
        or np.isinf(gross).any()
        or day.isna().any()
        or (day.dt.year < 2021).any()
    ):
        raise ValueError("Invalid entry features, payoffs or dates")
    year = day.dt.year.to_numpy()
    forecast = np.zeros(len(X))
    train_n = np.zeros(len(X), dtype=int)
    for current in np.unique(year):
        live = year == current
        train = np.flatnonzero(np.isfinite(gross) & (year < current))
        train_n[live] = len(train)
        prior = day.iloc[train].to_numpy("datetime64[D]")
        months, ids = np.unique(prior.astype("datetime64[M]"), return_inverse=True)
        if len(months) < MIN_MONTHS:
            continue
        _, group, counts = np.unique(prior, return_inverse=True, return_counts=True)
        weights = 1.0 / counts[group]
        target = gross[train, None]
        linear = _ridge(x[train], target, weights, x[live])
        forest = _forest(x[train], target, weights, ids, x[live])
        forecast[live] = (linear[:, 0] + forest[:, 0]) / 2
    if not np.isfinite(forecast).all():
        raise ArithmeticError("Nonfinite entry forecast")
    return pd.DataFrame(
        dict(gross=forecast, trade=forecast > PAIR_COST, train_n=train_n), index=X.index
    )
