"""Annual paired estimates for four actions at one simulated decision clock."""

import numpy as np
import pandas as pd

from .m2_sim import USD
from .m5_exits import TICK

ACTIONS = ("hold", "lock", "close", "trail")
MARGIN = TICK * USD
TREES, SEED, MIN_MONTHS = 96, 9049, 6


def _ridge(x, y, w, test):
    """Center with historical session weights and shrink all advantages toward zero."""
    mass = w.sum()
    mean = w @ x / mass
    sd = np.sqrt(w @ ((x - mean) ** 2) / mass)
    sd[sd < 1e-8] = 1.0
    z = np.clip((x - mean) / sd, -4, 4)
    center = w @ z / mass
    z -= center
    # Centered predictors let us solve for the intercept separately.
    intercept = (w @ y) / (mass + 30)
    gram = z.T @ (w[:, None] * z) + 0.5 * mass * np.eye(z.shape[1])
    coef = np.linalg.solve(gram, z.T @ (w[:, None] * y))
    live = np.clip((test - mean) / sd, -4, 4) - center
    return intercept + np.einsum("ij,jk->ik", live, coef)


def _tree(x, y, w, grow, seed, test):
    """Choose splits on some months and recompute all leaf means on the other months."""
    from sklearn.tree import DecisionTreeRegressor

    tree = DecisionTreeRegressor(
        max_depth=3,
        max_features=min(8, x.shape[1]),
        min_samples_leaf=20,
        min_weight_fraction_leaf=0.05,
        random_state=seed,
    ).fit(x[grow], y[grow], sample_weight=w[grow])
    leaf = tree.apply(x[~grow])
    mass = np.bincount(leaf, weights=w[~grow], minlength=tree.tree_.node_count)
    total = np.zeros((len(mass), y.shape[1]))
    np.add.at(total, leaf, w[~grow, None] * y[~grow])
    value = total / (mass[:, None] + 10)
    return value[tree.apply(test)]


def _forest(x, y, w, month_ids, test):
    rng = np.random.default_rng(SEED)
    count = month_ids.max() + 1
    total = np.zeros((len(test), y.shape[1]))
    x = np.ascontiguousarray(x, dtype=np.float32)
    test = np.ascontiguousarray(test, dtype=np.float32)
    for _ in range(TREES):
        split = rng.permutation(count)[: count // 2]
        grow = np.isin(month_ids, split)
        total += _tree(x, y, w, grow, int(rng.integers(2**31)), test)
    return total / TREES


def _choose(linear, forest):
    score = (linear + forest) / 2
    if not np.isfinite(score).all():
        raise ArithmeticError("Nonfinite paired forecast")
    eligible = (linear > 0) & (forest > 0) & (score > MARGIN)
    best = np.column_stack([np.zeros(len(score)), np.where(eligible, score, 0)])
    return score, np.asarray(ACTIONS)[best.argmax(axis=1)]


def fit_predict(X, Y, dates):
    """Predict fixed-action gross differences per contract, preserving input order.

    The caller supplies one decision type per call. All four columns in Y must
    be NaN on stress rows. A missing action excludes the entire row from all
    future fits, but never excludes it from scoring. Stress rows may be appended
    after ordinary rows, so a date mask, not position, selects the history.
    """
    if (
        not X.index.equals(Y.index)
        or not X.index.equals(dates.index)
        or not X.columns.is_unique
        or not len(X.columns)
        or not Y.columns.is_unique
        or set(Y) != set(ACTIONS)
    ):
        raise ValueError("Misaligned signal, action or date schema")
    x = X.to_numpy(float, na_value=np.nan)
    outcomes = Y[list(ACTIONS)].to_numpy(float, na_value=np.nan)
    day = pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    if (
        not np.isfinite(x).all()
        or np.isinf(outcomes).any()
        or day.isna().any()
        or (day.dt.year < 2021).any()
    ):
        raise ValueError("Invalid decision features, payoffs or dates")
    year = day.dt.year.to_numpy()
    complete = np.isfinite(outcomes).all(axis=1)
    scores = np.zeros_like(outcomes)
    choice = np.full(len(X), "hold", dtype=object)
    train_n = np.zeros(len(X), dtype=int)
    for current in np.unique(year):
        train = np.flatnonzero(complete & (year < current))
        live = year == current
        train_n[live] = len(train)
        prior = day.iloc[train].to_numpy("datetime64[D]")
        months, ids = np.unique(prior.astype("datetime64[M]"), return_inverse=True)
        if len(months) < MIN_MONTHS:
            continue
        _, group, counts = np.unique(prior, return_inverse=True, return_counts=True)
        weights = 1.0 / counts[group]
        delta = outcomes[train, 1:] - outcomes[train, :1]
        linear = _ridge(x[train], delta, weights, x[live])
        forest = _forest(x[train], delta, weights, ids, x[live])
        scores[live, 1:], choice[live] = _choose(linear, forest)

    out = pd.DataFrame(scores, index=X.index, columns=["score_" + a for a in ACTIONS])
    out["train_n"] = train_n
    out["choice"] = choice
    return out
