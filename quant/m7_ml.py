"""Month-blocked, honest regression trees for symmetric MES brackets.

The caller supplies strictly historical, resolved outcomes to fit. Each payoff
is the gross LONG result divided by initial dollar risk. Expenses and the cash
decision are handled once by the caller after returning to dollars.
"""

import numpy as np
import pandas as pd

VERSION = "m7-month-forest-1"
SEED, TREES_PER_VIEW, DEPTH = 7007, 48, 5
PRIOR = 0.01
CONTEXT = (
    "x_cash",
    "x_strength",
    "x_atr",
    "x_prior_level",
    "x_opening_level",
    "x_value_level",
    "x_wall_level",
    "x_market_clock_range",
)


def _columns(x):
    """Sort both feature sets so the seeded fits ignore input column order."""
    approach, absolute = [], []
    for name in sorted(x.columns):
        if name.startswith(("x_", "r_", "z_")) and name not in ("x_side", "x_direction"):
            approach.append(name)
        if name.startswith(("m_", "z_")) or name in CONTEXT:
            absolute.append(name)
    return approach, absolute


def _direction(x):
    if not isinstance(x, pd.DataFrame) or not x.columns.is_unique or "z_d" not in x:
        raise ValueError("Expected distinct predictors including z_d")
    d = x["z_d"].to_numpy(float, na_value=np.nan)
    if not np.isin(d, (-1, 1)).all():
        raise ValueError("Approach must be -1 or 1")
    return d


def _matrix(x, features):
    if not set(features).issubset(x.columns):
        raise ValueError("Missing fitted predictor")
    # sklearn learns thresholds on single-precision predictors. Use the same
    # representation when traversing the exported trees.
    a = x[features].to_numpy(np.float32, na_value=np.nan)
    if not np.isfinite(a).all():
        raise ValueError("Nonfinite predictor")
    return np.ascontiguousarray(a)


def _tree(a, y, weights, months, group, rng):
    from sklearn.tree import DecisionTreeRegressor

    # Every overlapping path in a session stays on one side of this split.
    split = rng.permutation(len(months))[: len(months) // 2]
    discovery = np.zeros(len(months), dtype=bool)
    discovery[split] = True
    grow = discovery[group]
    seed = int(rng.integers(2**31))
    estimator = DecisionTreeRegressor(
        criterion="squared_error",
        max_depth=DEPTH,
        max_features=min(8, a.shape[1]),
        min_samples_leaf=max(32, int(grow.sum()) // 100),
        min_weight_fraction_leaf=0.01,
        random_state=seed,
    ).fit(a[grow], y[grow], sample_weight=weights[grow])
    tree = estimator.tree_

    # Discard all node means from the split search. Use the remaining months
    # to estimate leaf payoffs, with zero for a leaf missing from those months.
    leaf = estimator.apply(a[~grow])
    w = weights[~grow]
    total = np.bincount(leaf, weights=w * y[~grow], minlength=tree.node_count)
    mass = np.bincount(leaf, weights=w, minlength=tree.node_count)
    value = total / (mass + PRIOR * w.sum())
    if not np.isfinite(value).all():
        raise ArithmeticError("Invalid leaf estimate")
    return dict(
        seed=seed,
        discovery=months[discovery].astype(str).tolist(),
        feature=tree.feature.tolist(),
        threshold=tree.threshold.tolist(),
        left=tree.children_left.tolist(),
        right=tree.children_right.tolist(),
        value=value.tolist(),
    )


def fit(x, y, weights, dates):
    """Fit on historical rows in date order. Return a JSON-compatible model."""
    d = _direction(x)
    y, weights = np.asarray(y, float), np.asarray(weights, float)
    dates = np.asarray(dates, dtype="datetime64[D]")
    if (
        y.shape != d.shape
        or weights.shape != d.shape
        or dates.shape != d.shape
        or not np.isfinite(y).all()
        or not np.isfinite(weights).all()
        or (weights <= 0).any()
        or np.isnat(dates).any()
        or (dates[1:] < dates[:-1]).any()
    ):
        raise ValueError("Need finite payoffs, positive weights and sorted dates, one per row")
    months, group = np.unique(dates.astype("datetime64[M]"), return_inverse=True)
    if len(months) < 2:
        raise ValueError("Need at least two training months")
    rng = np.random.default_rng(SEED)
    model = dict(version=VERSION, n_train=len(x), trained_through=str(dates[-1]))
    approach, absolute = _columns(x)
    for key, columns, target in (("approach", approach, y * d), ("absolute", absolute, y)):
        a = _matrix(x, columns)
        trees = [_tree(a, target, weights, months, group, rng) for _ in range(TREES_PER_VIEW)]
        model[key] = dict(features=columns, trees=trees)
    return model


def _scores(tree, a, rows):
    # The thresholds stay float64 even where adjacent predictors differ by
    # only one representable float32 value.
    feature = np.asarray(tree["feature"])
    threshold = np.asarray(tree["threshold"])
    left, right = np.asarray(tree["left"]), np.asarray(tree["right"])
    node = np.zeros(len(a), dtype=np.intp)
    for _ in range(DEPTH):
        j = feature[node]
        move_left = a[rows, np.maximum(j, 0)] <= threshold[node]
        node = np.where(j < 0, node, np.where(move_left, left[node], right[node]))
    return np.asarray(tree["value"])[node]


def predict(model, x):
    """Predict long gross in units of initial risk, preserving input row order."""
    if model["version"] != VERSION:
        raise ValueError("Unknown forest version")
    d = _direction(x)
    rows = np.arange(len(x))
    total = np.zeros(len(x))
    for key, rotation in (("approach", d), ("absolute", 1.0)):
        view = model[key]
        a = _matrix(x, view["features"])
        result = np.zeros(len(x))
        for tree in view["trees"]:
            result += _scores(tree, a, rows)
        total += rotation * result
    return total / (2 * TREES_PER_VIEW)
