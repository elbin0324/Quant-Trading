"""Frozen SPY regression in basis points. See docs/sp-gamma-protocol.md.

Prediction needs only NumPy and a JSON model. Each tree uses a complete binary
layout in breadth-first order. The first 63 nodes store feature indices and
thresholds. The last 64 store outputs. Short branches repeat the same value
at every descendant leaf, with harmless feature-zero splits for padding.
"""

import numpy as np

_VERSION = "spy-ridge-extra-trees-v1"
_TREES = 64
_DEPTH = 6
_LEAVES = 2**_DEPTH
_BATCH = 1024


def _names(features):
    if (
        not isinstance(features, list)
        or not features
        or not all(isinstance(f, str) and f.strip() for f in features)
        or len(set(features)) != len(features)
    ):
        raise ValueError("Expected unique nonempty feature names")
    return len(features)


def _matrix(x, width):
    x = np.asarray(x)
    if x.ndim != 2 or x.shape[1] != width or x.dtype.kind not in "iuf":
        raise ValueError(f"Expected a numeric matrix with {width} feature columns")
    if not np.isfinite(x).all():
        raise ValueError("Expected finite feature values")
    return x


def _export(tree):
    nodes = np.array([0])
    feature, threshold = [], []
    for _ in range(_DEPTH):
        left, right = tree.children_left[nodes], tree.children_right[nodes]
        terminal = left == -1
        feature.extend(np.where(terminal, 0, tree.feature[nodes]).tolist())
        threshold.extend(np.where(terminal, 0.0, tree.threshold[nodes]).tolist())
        nodes = np.column_stack(
            (
                np.where(terminal, nodes, left),
                np.where(terminal, nodes, right),
            )
        ).ravel()
    return dict(feature=feature, threshold=threshold, value=tree.value[nodes, 0, 0].tolist())


def fit(x: np.ndarray, y: np.ndarray, features: list[str]) -> dict:
    """Fit on training rows alone and check the exported model on every input row."""
    from sklearn.ensemble import ExtraTreesRegressor
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    x = _matrix(x, _names(features)).astype(np.float64, copy=False)
    y = np.asarray(y, dtype=np.float64)
    if not len(x) or y.shape != (len(x),) or not np.isfinite(y).all():
        raise ValueError("Expected one finite target per training row and nonempty training data")
    target = np.clip(y, -30.0, 30.0)
    with threadpool_limits(limits=1):
        scaler = StandardScaler()
        z = scaler.fit_transform(x)
        ridge = Ridge(alpha=0.01 * len(x)).fit(z, target)
        forest = ExtraTreesRegressor(
            n_estimators=_TREES,
            max_depth=_DEPTH,
            min_samples_leaf=300,
            random_state=37517,
            n_jobs=2,
        ).fit(z, target)
        model = dict(
            version=_VERSION,
            features=list(features),
            mean=scaler.mean_.tolist(),
            scale=scaler.scale_.tolist(),
            intercept=float(ridge.intercept_),
            coef=ridge.coef_.tolist(),
            importances=forest.feature_importances_.tolist(),
            trees=[_export(estimator.tree_) for estimator in forest.estimators_],
        )
        reference = (ridge.predict(z) + forest.predict(z)) / 2
    del z
    portable = predict(model, x)
    if not np.allclose(portable, reference, rtol=1e-11, atol=1e-11):
        raise RuntimeError("Exported predictions disagree with fitted SPY regressors")
    return model


def _parameters(model):
    if not isinstance(model, dict) or model.get("version") != _VERSION:
        raise ValueError("Unsupported SPY regression model")
    try:
        width = _names(model["features"])
        vectors = np.asarray(
            [model[key] for key in ("mean", "scale", "coef", "importances")],
            dtype=float,
        )
        intercept = float(model["intercept"])
        trees = model["trees"]
        indices = np.asarray([t["feature"] for t in trees])
        thresholds = np.asarray([t["threshold"] for t in trees], dtype=float)
        leaves = np.asarray([t["value"] for t in trees], dtype=float)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Malformed SPY regression model") from exc
    if (
        vectors.shape != (4, width)
        or not np.isfinite(vectors).all()
        or (vectors[1] <= 0).any()
        or not np.isfinite(intercept)
        or indices.shape != (_TREES, _LEAVES - 1)
        or indices.dtype.kind not in "iu"
        or indices.min() < 0
        or indices.max() >= width
        or thresholds.shape != indices.shape
        or not np.isfinite(thresholds).all()
        or leaves.shape != (_TREES, _LEAVES)
        or not np.isfinite(leaves).all()
    ):
        raise ValueError("Invalid SPY model dimensions, indices or numeric parameters")
    layers = []
    for depth in range(_DEPTH):
        columns = slice(2**depth - 1, 2 ** (depth + 1) - 1)
        layers.append((indices[:, columns].ravel(), thresholds[:, columns].ravel()))
    return vectors[0], vectors[1], vectors[2], intercept, layers, leaves.ravel()


def predict(model: dict, x: np.ndarray) -> np.ndarray:
    """Return one uncapped gross forecast in bp per row in model['features'] order."""
    mean, scale, coef, intercept, layers, leaves = _parameters(model)
    x = _matrix(x, len(mean))
    result = np.empty(len(x), dtype=np.float64)
    for start in range(0, len(x), _BATCH):
        batch = x[start : start + _BATCH]
        z = (batch - mean) / scale
        linear = np.einsum("ij,j->i", z, coef) + intercept
        # sklearn trees read float32 observations and compare with double
        # thresholds. Keep ridge and standardization in double precision.
        values = z.astype(np.float32).ravel()
        if not np.isfinite(values).all() or not np.isfinite(linear).all():
            raise ValueError("Standardized features or forecasts exceed numeric limits")
        offsets = np.arange(len(batch))[:, None] * len(mean)
        # Flatten trees side by side within each layer. Left and right children
        # of node k are at 2k and 2k+1 in the next layer, for all rows at once.
        node = np.arange(_TREES)
        for indices, thresholds in layers:
            right = values[offsets + indices[node]] > thresholds[node]
            node = 2 * node + right
        result[start : start + len(batch)] = (linear + leaves[node].mean(axis=1)) / 2
    return result
