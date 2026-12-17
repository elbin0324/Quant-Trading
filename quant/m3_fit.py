"""Quarterly action-value models. Portable single-event inference, no pickle."""

from __future__ import annotations

from bisect import bisect_left
from copy import deepcopy
from datetime import date
from hashlib import sha256
from math import isfinite
from operator import itemgetter

VERSION = "mes-action-value-3"
VARIANTS = ("full", "linear", "no_memory", "no_context", "count_only", "no_walls")
FEE = 3.72
DAILY = 2.25
_CACHE = {}


def _include(variant, k):
    if variant == "no_memory":
        return not k.startswith("mem_")
    if variant == "count_only":
        return k == "mem_count" or not k.startswith("mem_")
    if variant == "no_context":
        return not k.startswith(("vol_", "opt_", "mem_vol_", "mem_opt_"))
    if variant == "no_walls":
        return not k.startswith(("opt_", "mem_opt_"))
    return True


def _matrix(rows, names):
    import numpy as np

    take = itemgetter(*names)
    try:
        x = np.fromiter((take(r["x"]) for r in rows), dtype=(float, (len(names),)), count=len(rows))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid predictor") from exc
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite predictor")
    return x


def _tree(nodes):
    # Leaf values already include shrinkage. Internal means are *only* for attribution.
    out = [None] * len(nodes)
    for i in range(len(nodes) - 1, -1, -1):
        n = nodes[i]
        if n["is_leaf"]:
            out[i] = [-1, 0, 0, 0, float(n["value"])]
        else:
            left, right = int(n["left"]), int(n["right"])
            mean = (
                nodes[left]["count"] * out[left][4] + nodes[right]["count"] * out[right][4]
            ) / n["count"]
            out[i] = [int(n["feature_idx"]), float(n["num_threshold"]), left, right, float(mean)]
    return out


def _estimate(x, y, filled, weights, nonlinear):
    """Two-target weighted ridge and a shallow residual booster for gross R."""
    import numpy as np

    w = weights / weights.sum()
    mu = w @ x
    z = x - mu
    sd = np.sqrt(w @ (z**2))
    sd[sd < 1e-9] = 1
    z /= sd
    np.clip(z, -4, 4, out=z)
    targets = np.column_stack((y, filled))
    center = w @ z
    z -= center
    gram = z.T @ (z * w[:, None])
    base = w @ targets
    constant = np.all(targets == targets[0], axis=0)
    base[constant] = targets[0, constant]
    beta = np.linalg.solve(gram + 0.2 * np.eye(len(mu)), z.T @ (w[:, None] * (targets - base)))
    intercept = base - center @ beta
    trees = []
    if nonlinear:
        from sklearn.ensemble import HistGradientBoostingRegressor

        residual = y - base[0] - z @ beta[:, 0]
        del z
        model = HistGradientBoostingRegressor(
            max_iter=32,
            learning_rate=0.075,
            max_leaf_nodes=7,
            max_depth=3,
            max_bins=32,
            min_samples_leaf=max(64, len(y) // 200),
            l2_regularization=128,
            early_stopping=False,
            random_state=3107,
        ).fit(x, residual, sample_weight=w * len(w))
        intercept[0] += float(model._baseline_prediction[0, 0])
        trees = [_tree(p[0].nodes) for p in model._predictors]
    return dict(
        mean=mu.tolist(),
        scale=sd.tolist(),
        base=intercept.tolist(),
        coef=beta.tolist(),
        trees=trees,
    )


def _batch(params, x):
    import numpy as np

    # Accumulate in the same order as the single-event Python scorer.
    gross, fill = np.tile(params["base"], (len(x), 1)).T.copy()
    for column, mu, sd, (b, f) in zip(
        x.T, params["mean"], params["scale"], params["coef"], strict=True
    ):
        z = np.clip((column - mu) / sd, -4, 4)
        gross += z * b
        fill += z * f
    for tree in params["trees"]:
        idx, cut, left, right, value = np.asarray(tree).T
        idx, left, right = idx.astype(int), left.astype(int), right.astype(int)
        node = np.zeros(len(x), int)
        rows = np.arange(len(x))
        for _ in range(3):
            k = idx[node]
            nxt = np.where(x[rows, k] <= cut[node], left[node], right[node])
            node = np.where(k < 0, node, nxt)
        gross += value[node]
    return gross, np.clip(fill, 0, 1)


def _calibrate(winners, raw, y, weight):
    """Prior OOF winners only. One action per time, no invented performance floor."""
    import numpy as np

    ids = np.concatenate(winners)
    f, actual, w = raw[ids], y[ids], weight[ids]
    w = w / w.mean()
    center, mean = np.average(f, weights=w), np.average(actual, weights=w)
    u = f - center
    slope = float(np.clip(((u * w) @ (actual - mean)) / (25 + (u * w) @ u), 0, 1))
    return float(mean - slope * center), slope


def _winners(rank, start):
    """Stable first maximum among actions at each timestamp."""
    import numpy as np

    counts = np.diff(np.r_[start, len(rank)])
    best = np.maximum.reduceat(rank, start)
    tied = rank == np.repeat(best, counts)
    return np.minimum.reduceat(np.where(tied, np.arange(len(rank)), len(rank)), start)


def _threshold(rank, time, days):
    """Use the earlier opportunity stream to estimate a cutoff, with a spacing proxy."""
    import numpy as np

    cuts = np.unique(rank)
    target = DAILY * days
    lo, hi = 0, len(cuts)
    best = (float("inf"), 0, 0)
    while lo < hi:
        mid = (lo + hi) // 2
        eligible = time[rank >= cuts[mid]]
        chosen = eligible[np.r_[True, np.diff(eligible // 86400) != 0]]
        count = len(chosen)
        for _ in range(2):
            next_time = eligible[
                np.minimum(np.searchsorted(eligible, chosen + 300), len(eligible) - 1)
            ]
            chosen = next_time[
                (next_time // 86400 == chosen // 86400) & (next_time >= chosen + 300)
            ]
            count += len(chosen)
        best = min(best, (abs(count - target), -float(cuts[mid]), count))
        if count >= target:
            lo = mid + 1
        else:
            hi = mid
    return -best[1], best[2]


def _quarters(asof):
    return [
        f"{year}-{month:02}-01"
        for year in range(2020, int(asof[:4]) + 1)
        for month in (1, 4, 7, 10)
        if "2020-07-01" <= f"{year}-{month:02}-01" <= asof
    ]


def _panel(rows, days, asof):
    import numpy as np

    calendar = sorted(d for d in days if "2020-01-01" <= d < asof)
    dayid = {d: i for i, d in enumerate(calendar)}
    if len(dayid) != len(calendar) or any(date.fromisoformat(d).isoformat() != d for d in calendar):
        raise ValueError("Expected distinct ISO session dates")
    prior = [r for r in rows if "2020-01-01" <= r["date"] < asof]
    if not prior:
        raise ValueError("No earlier training sessions")
    prior.sort(key=itemgetter("date", "s"))
    names = tuple(sorted(prior[0]["x"]))
    if not names or not all(isinstance(k, str) and k for k in names):
        raise ValueError("Expected named features")
    if any(len(r["x"]) != len(names) or r["date"] not in dayid for r in prior):
        raise ValueError("Inconsistent features or unknown session date")
    x = _matrix(prior, names)
    day = np.array([dayid[r["date"]] for r in prior])
    s, risk, gross, cost = np.asarray(
        [itemgetter("s", "risk", "gross", "cost")(r) for r in prior], float
    ).T
    if (
        not np.isfinite([s, risk, gross, cost]).all()
        or (risk <= 0).any()
        or ((cost != 0) & (cost != FEE)).any()
        or ((cost == 0) & (gross != 0)).any()
        or ((s < 0) | (s >= 86400) | (s != np.floor(s))).any()
    ):
        raise ValueError("Invalid decision second, exposure or resolved payoff")
    time = day * 86400 + s.astype(int)
    starts = np.r_[0, np.flatnonzero(np.diff(time)) + 1]
    group_size = np.diff(np.r_[starts, len(day)])
    weights = np.bincount(day[starts])[day] ** -0.5
    train_w = weights / np.repeat(group_size, group_size)
    y, filled = np.clip(gross / risk, -5, 5), cost > 0
    # Hash data by quarter so append-only stage runs can reuse identical earlier fits.
    digest = sha256(repr(names).encode())
    folds = []
    last = 0
    for q in _quarters(asof):
        end = int(day.searchsorted(bisect_left(calendar, q)))
        for a in (x, time, risk, y, filled, train_w):
            digest.update(np.ascontiguousarray(a[last:end]))
        folds.append((q, end, digest.digest()))
        last = end
    # The booster repeatedly scans single columns at each expanding refit.
    x = np.asfortranarray(x)
    return calendar, names, x, time, starts, risk, y, filled, weights, train_w, folds


def _walk(panel, asofs, variant):
    import numpy as np

    calendar, names, x, time, starts, risk, y, filled, weights, train_w, folds = panel
    columns = [i for i, k in enumerate(names) if _include(variant, k)]
    if not columns:
        raise ValueError("No predictors after ablation")
    if len(columns) < len(names):
        names = tuple(names[j] for j in columns)
        x = np.asfortranarray(x[:, columns])
    nonlinear = variant != "linear"
    raw, p_fill = np.empty(len(x)), np.empty(len(x))
    intercept, slope = 0.0, 1.0
    results, history, winners = {}, [], []
    first = folds[0][1]
    if first == 0:
        raise ValueError("Need initial training data before July 2020")
    first_group = int(starts.searchsorted(first))
    for index, (q, i, digest) in enumerate(folds):
        j = folds[index + 1][1] if index + 1 < len(folds) else i
        if j == i and q not in asofs:
            continue
        key = (names, nonlinear, digest)
        if key not in _CACHE:
            if len(_CACHE) >= 256:
                _CACHE.clear()
            _CACHE[key] = _estimate(x[:i], y[:i], filled[:i], train_w[:i], nonlinear)
        params = _CACHE[key]
        group = int(starts.searchsorted(i))
        if q in asofs:
            if not winners:
                raise ValueError("Need earlier out-of-quarter predictions for calibration")
            cal_days = bisect_left(calendar, q) - bisect_left(calendar, "2020-07-01")
            # Rescore past raw predictions on today's scale for a comparable cutoff.
            ranks = (intercept + slope * raw[first:i]) - FEE * p_fill[first:i] / risk[first:i]
            past = starts[first_group:group]
            cutoff, count = _threshold(
                np.maximum.reduceat(ranks, past - first), time[past], cal_days
            )
            results[q] = dict(
                version=VERSION,
                asof=q,
                variant=variant,
                features=list(names),
                fee=FEE,
                trained_through=calendar[time[i - 1] // 86400],
                n_train=i,
                cal_intercept=intercept,
                cal_slope=slope,
                n_calibration=group - first_group,
                folds=history.copy(),
                calibration_days=cal_days,
                calibration_count=count,
                target_per_day=DAILY,
                threshold=cutoff,
                params=deepcopy(params),
            )
        if j > i:
            raw[i:j], p_fill[i:j] = _batch(params, x[i:j])
            ranks = (intercept + slope * raw[i:j]) - FEE * p_fill[i:j] / risk[i:j]
            pick = _winners(ranks, starts[group : starts.searchsorted(j)] - i) + i
            winners.append(pick)
            history.append(dict(quarter=q, train=i, scored=j - i, chosen=len(pick)))
            intercept, slope = _calibrate(winners, raw, y, weights)
    return results


def fit_range(rows, days, asofs, *, variants=VARIANTS):
    """One expanding walk, returning {quarter_start: {variant: portable model}}."""
    from threadpoolctl import threadpool_limits

    keys = sorted(set(asofs))
    if not keys or any(
        date.fromisoformat(q).isoformat() != q
        or q < "2021-01-01"
        or q[5:] not in ("01-01", "04-01", "07-01", "10-01")
        for q in keys
    ):
        raise ValueError("Expected ISO prediction quarter starts from 2021")
    if not variants or not set(variants) <= set(VARIANTS):
        raise ValueError("Unknown model variant")
    panel = _panel(rows, days, keys[-1])
    out = {q: {} for q in keys}
    if any(v != "linear" for v in variants):
        import sklearn.ensemble  # noqa: F401  load OpenMP before limiting its threads
    with threadpool_limits(limits=3), threadpool_limits(limits=1, user_api="blas"):
        for variant in variants:
            for q, model in _walk(panel, keys, variant).items():
                out[q][variant] = model
    return out


def fit_all(rows, days, asof, *, variants=VARIANTS):
    return fit_range(rows, days, [asof], variants=variants)[asof]


def fit(rows, days, asof, *, variant="full"):
    return fit_all(rows, days, asof, variants=(variant,))[variant]


def _decision(model, raw, p_fill, risk):
    risk = float(risk)
    if model["version"] != VERSION or not isfinite(risk) or risk <= 0:
        raise ValueError("Invalid model version or exposure")
    gross_r = model["cal_intercept"] + model["cal_slope"] * raw
    gross, cost = gross_r * risk, model["fee"] * p_fill
    net = gross - cost
    if not isfinite(net):
        raise ValueError("Nonfinite forecast")
    rank = gross_r - cost / risk
    ranked = rank >= model["threshold"]
    return dict(
        gross=gross,
        cost=cost,
        net=net,
        raw_r=raw,
        gross_r=gross_r,
        p_fill=p_fill,
        rank=rank,
        threshold=model["threshold"],
        ranked=ranked,
        eligible=ranked and net > 0,
    )


def score_many(model, rows):
    """Score in input order using only x and risk, ignoring all future outcomes."""
    if not rows:
        return []
    x = _matrix(rows, model["features"])
    raw, fill = _batch(model["params"], x)
    return [
        _decision(model, float(r), float(f), row["risk"])
        for r, f, row in zip(raw, fill, rows, strict=True)
    ]


def _predict(model, x, risk, explain):
    names, p = model["features"], model["params"]
    try:
        values = [float(x[k]) for k in names]
    except (TypeError, KeyError, ValueError) as exc:
        raise ValueError("Invalid predictor") from exc
    if not all(map(isfinite, values)):
        raise ValueError("Nonfinite predictor")
    raw, fill = p["base"]
    base = raw
    terms = []
    for value, mu, sd, (b, f) in zip(values, p["mean"], p["scale"], p["coef"], strict=True):
        z = max(-4.0, min(4.0, (value - mu) / sd))
        raw += z * b
        fill += z * f
        terms.append(z * b)
    for tree in p["trees"]:
        base += tree[0][4]
        node = tree[0]
        while node[0] >= 0:
            k, cut, left, right, mean = node
            node = tree[left if values[k] <= cut else right]
            terms[k] += node[4] - mean
        raw += node[4]
    result = _decision(model, raw, max(0.0, min(1.0, fill)), risk)
    if not explain:
        return result
    slope = model["cal_slope"]
    return dict(
        baseline=float(risk) * (model["cal_intercept"] + slope * base),
        contributions={k: float(risk) * slope * t for k, t in zip(names, terms, strict=True)},
        cost=result["cost"],
    )


def score(model, x, risk):
    """Standard-library single-event inference on a JSON-decoded model."""
    return _predict(model, x, risk, False)


def explain(model, x, risk):
    """Additive USD gross decomposition with a separate expected cost."""
    return _predict(model, x, risk, True)
