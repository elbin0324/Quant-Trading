"""Half-year walk-forward estimates of net dollars per available MES action.

The pooled booster sees one row per interaction. The linear model shares
information across plans but retains a separate coefficient vector for each.
Only completed earlier half-years enter either fitting or calibration.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

VERSION = "mes-conditional-net-4"
COLUMNS = ("score", "raw", "uncertainty")
POINT = 5.0


def _geometry(rows):
    """Ex-ante scale in USD and plan predictors, excluding realized fills."""
    mark, stop, target, atr, horizon = (
        rows[name].to_numpy(float) for name in ("mark", "stop", "target", "x_atr", "horizon")
    )
    risk = POINT * np.abs(mark - stop)
    target = POINT * np.abs(mark - target)
    timed = np.isnan(target)
    if (
        not np.isfinite([risk, atr, horizon]).all()
        or np.any((risk <= 0) | (atr <= 0) | (horizon <= 0))
        or np.any(np.isinf(target) | (target <= 0))
    ):
        raise ValueError("Expected finite positive ATR, stop, horizon and any target distance")
    sigma = POINT * atr * np.sqrt(np.pi / 8 * horizon / 60)
    reward = np.where(timed, np.maximum(2 * risk, sigma), target)
    scale = np.maximum(POINT, np.minimum(sigma, np.sqrt(risk * reward)))
    extra = np.column_stack(
        (
            risk,
            risk / (POINT * atr),
            np.where(timed, 0, target / risk),
            horizon,
            sigma / risk,
            scale,
        )
    )
    return scale, extra


def _groups(rows):
    """Give simultaneous plans a joint vote, discount crowded sessions and half-hours."""
    day = pd.factorize(rows["date"])[0]
    seconds = rows["s"].to_numpy(float)
    if np.any((seconds < 0) | (seconds >= 86400) | (seconds != np.floor(seconds))):
        raise ValueError("Invalid decision second")
    time = 86400 * day + seconds.astype(int)
    if np.any(np.diff(time) < 0):
        raise ValueError("Expected rows ordered by date and second")
    first = np.r_[0, np.flatnonzero(np.diff(time)) + 1]
    counts = np.diff(np.r_[first, len(rows)])
    event = np.repeat(np.arange(len(first)), counts)
    slot = time // 1800
    daily = np.bincount(day[first])[day]
    local = np.bincount(slot[first])[slot]
    weight = 1.0 / (counts[event] * np.sqrt(daily * local))
    return day, event, first, weight


def _calibration(blocks):
    """Attenuate the prior out-of-sample slope using session-clustered errors."""
    result = dict(n_sessions=0, slope=None, slope_se=None, multiplier=0.0)
    if not blocks:
        return result
    cov, var = np.concatenate(blocks).T
    n = len(var)
    result["n_sessions"] = n
    if n < 2 or var.sum() < 1e-12:
        return result
    slope = cov.sum() / var.sum()
    se = np.sqrt(n / (n - 1) * np.sum((cov - slope * var) ** 2)) / var.sum()
    return dict(
        n_sessions=n,
        slope=float(slope),
        slope_se=float(se),
        multiplier=float(np.clip(slope / (1 + (se / 0.5) ** 2), 0, 1)),
    )


def _record(blocks, rows, raw):
    """Center within each plan and prediction half-year, then aggregate by date."""
    day, _, _, w = _groups(rows)
    plans = rows["plan"].to_numpy()
    net = rows["net"].to_numpy(float)
    for name in np.unique(plans):
        take = plans == name
        weights = w[take]
        x = raw[take] - np.average(raw[take], weights=weights)
        y = net[take] - np.average(net[take], weights=weights)
        _, d = np.unique(day[take], return_inverse=True)
        cov = np.bincount(d, weights * x * y)
        var = np.bincount(d, weights * x**2)
        blocks.setdefault(name, []).append(np.column_stack((cov, var)))


def _standardize(x, params):
    z = np.clip((x - params["mean"]) / params["sd"], -4, 4)
    return z - params["center"]


def _ridge(x, extra, event, scale, net, weight, plans, blocks):
    """Solve shared + plan-specific ridge for normalized mean and downside."""
    names = np.unique(plans)
    k = x.shape[1] + extra.shape[1]
    # One common block followed by one deviation block per plan.
    gram = np.eye((len(names) + 1) * k)
    gram[:k, :k] *= 0.75
    rhs = np.zeros((len(gram), 2))
    params, residual = {}, np.empty_like(net)
    for j, name in enumerate(names, 1):
        take = plans == name
        w = weight[take] / weight[take].sum()
        features = np.column_stack((x[event[take]], extra[take]))
        mean = w @ features
        sd = np.sqrt(w @ (features - mean) ** 2)
        sd[sd < 1e-9] = 1
        z = np.clip((features - mean) / sd, -4, 4)
        center = w @ z
        z -= center
        base = w @ net[take]
        downside = (np.minimum(net[take], 0) / scale[take]) ** 2
        loss = w @ downside
        residual[take] = (net[take] - base) / scale[take]
        targets = np.column_stack((residual[take], downside - loss))
        wz = z * (weight[take] / weight.sum())[:, None]
        xx, xy = z.T @ wz, wz.T @ targets
        s = slice(j * k, (j + 1) * k)
        gram[:k, :k] += xx
        gram[s, :k] = gram[:k, s] = xx
        gram[s, s] += xx
        rhs[:k] += xy
        rhs[s] = xy
        params[name] = dict(
            n_train=int(take.sum()),
            mean=mean.tolist(),
            sd=sd.tolist(),
            center=center.tolist(),
            base=float(base),
            loss=float(loss),
            calibration=_calibration(blocks.get(name)),
        )

    beta = np.linalg.solve(gram, rhs).reshape(len(names) + 1, k, 2)
    for j, name in enumerate(names, 1):
        p = params[name]
        coef = beta[0] + beta[j]
        p["coef"] = coef.tolist()
        take = plans == name
        z = _standardize(np.column_stack((x[event[take]], extra[take])), p)
        residual[take] -= z @ coef[:, 0]
    return params, residual


def _boost(x, y, weight):
    """Train with the research extra and store finite numerical splits in JSON."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    estimator = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.05,
        max_iter=40,
        max_depth=3,
        max_leaf_nodes=6,
        max_bins=32,
        max_features=0.7,
        min_samples_leaf=max(80, len(y) // 80),
        l2_regularization=128,
        early_stopping=False,
        random_state=4102,
    ).fit(x, y, sample_weight=weight / weight.mean())
    trees = []
    for (predictor,) in estimator._predictors:
        nodes = []
        for row in predictor.nodes:
            nodes.append(
                [
                    -1 if row["is_leaf"] else int(row["feature_idx"]),
                    float(row["num_threshold"]),
                    int(row["left"]),
                    int(row["right"]),
                    float(row["value"]),
                ]
            )
        trees.append(nodes)
    return dict(base=float(estimator._baseline_prediction[0, 0]), trees=trees)


def _tree_scores(boost, x):
    y = np.full(len(x), boost["base"])
    rows = np.arange(len(x))
    for nodes in boost["trees"]:
        feature, cut, left, right, value = np.asarray(nodes).T
        feature, left, right = feature.astype(int), left.astype(int), right.astype(int)
        node = np.zeros(len(x), dtype=int)
        for _ in range(3):
            j = feature[node]
            child = np.where(x[rows, j] <= cut[node], left[node], right[node])
            node = np.where(j < 0, node, child)
        y += value[node]
    return y


def _fit(rows, features, asof, blocks):
    _, event, first, weight = _groups(rows)
    # In this panel each timestamp has one proposal and several alternative exits.
    x = np.asfortranarray(rows.iloc[first][features].to_numpy(float))
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite training feature")
    plans = rows["plan"].to_numpy()
    net = rows["net"].to_numpy(float)
    scale, extra = _geometry(rows)
    params, residual = _ridge(x, extra, event, scale, net, weight, plans, blocks)
    w = np.bincount(event, weight)
    boost = _boost(x, np.bincount(event, weight * residual) / w, w)
    correction = _tree_scores(boost, x)[event]
    # Keep the fitted average in dollars at the observed plan baseline.
    uplift = net - scale * (residual - correction)
    for name, p in params.items():
        take = plans == name
        p["offset"] = float(np.average(uplift[take], weights=weight[take]) - p["base"])
    return dict(
        version=VERSION,
        asof=asof,
        trained_through=rows["date"].iloc[-1],
        n_train=len(rows),
        n_events=len(first),
        features=features.copy(),
        plans=params,
        boost=boost,
    )


def score_many(model, panel):
    """Replay any rows independently. Only action geometry and frozen features are read."""
    if model["version"] != VERSION:
        raise ValueError("Unexpected learner version")
    x = panel[model["features"]].to_numpy(float)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite predictor")
    plans = panel["plan"].to_numpy()
    scale, extra = _geometry(panel)
    correction = _tree_scores(model["boost"], x)
    out = np.empty((len(x), len(COLUMNS)))
    for name in np.unique(plans):
        if name not in model["plans"]:
            raise ValueError(f"No earlier resolved attempts for {name}")
        p = model["plans"][name]
        take = plans == name
        z = _standardize(np.column_stack((x[take], extra[take])), p)
        linear, loss = np.einsum("ij,jk->ik", z, p["coef"]).T
        delta = scale[take] * (linear + correction[take]) - p["offset"]
        out[take, 0] = p["base"] + p["calibration"]["multiplier"] * delta
        out[take, 1] = p["base"] + delta
        out[take, 2] = scale[take] * np.sqrt(np.maximum(0.0, p["loss"] + loss))
    return pd.DataFrame(out, index=panel.index, columns=COLUMNS)


def _resolved(rows):
    valid = rows["reason"].to_numpy() != "unresolved"
    if not np.isfinite(rows["net"].to_numpy(float)[valid]).all():
        raise ValueError("Nonfinite resolved net outcome")
    return valid


def predict(panel, asofs, *, models=None):
    """Score requested calendar half-years from 2021 onward, keeping the input index.

    Supply a dict as models to retain JSON-compatible parameters for score_many.
    Missing half-years in asofs still contribute earlier out-of-sample calibration.
    """
    from sklearn import ensemble  # noqa: F401  load OpenMP before limiting the fit
    from threadpoolctl import threadpool_limits

    requested = set(asofs)
    if not requested or any(
        len(q) != 10 or q < "2021-01-01" or q[4:] not in ("-01-01", "-07-01") for q in requested
    ):
        raise ValueError("Expected January or July starts from 2021")
    if not panel["date"].is_monotonic_increasing:
        raise ValueError("Expected panel sorted by session date")
    dates = panel["date"].to_numpy()
    features = sorted(name for name in panel if name.startswith("x_"))
    out = pd.DataFrame(np.nan, index=panel.index, columns=COLUMNS)
    last = max(requested)
    boundaries = pd.date_range("2020-07-01", last, freq="6MS").strftime("%Y-%m-%d")
    first = dates.searchsorted("2020-01-01")
    blocks = {}
    with threadpool_limits(limits=1):
        for q in boundaries:
            end = f"{int(q[:4]) + 1}-01-01" if q[5:7] == "07" else q[:4] + "-07-01"
            i, j = dates.searchsorted([q, end])
            if i == j and q not in requested:
                continue
            history = panel.iloc[first:i]
            valid = _resolved(history)
            if not valid.any():
                if q not in requested:
                    continue
                raise ValueError("No earlier resolved training actions")
            model = _fit(history if valid.all() else history[valid], features, q, blocks)
            if models is not None and q in requested:
                models[q] = model
            if i == j:
                continue
            current = panel.iloc[i:j]
            prediction = score_many(model, current)
            if q in requested:
                out.iloc[i:j] = prediction.to_numpy()
            if q < last:
                resolved = _resolved(current)
                if resolved.any():
                    _record(blocks, current[resolved], prediction["raw"].to_numpy()[resolved])
    return out
