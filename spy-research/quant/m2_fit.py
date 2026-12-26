"""Annual, causal payoff forecasts for Model 2. Single-event inference uses stdlib."""

import json
from collections import Counter
from copy import deepcopy
from datetime import date
from hashlib import sha256
from math import fsum, isfinite
from pathlib import Path

VERSION = "mes-event-payoff-2"
KINDS = ("rejection", "failure", "retest")
PER_DAY = 2.5
_CACHE = {}


def _ridge(x, y, w, penalty):
    """Normalized weights. Leave the intercept unpenalized."""
    import numpy as np

    mu = w @ x
    centered = x - mu
    gram = centered.T @ (centered * w[:, None])
    beta = np.linalg.solve(gram + penalty * np.eye(len(mu)), centered.T @ (w * y))
    return float(w @ y - mu @ beta), beta


def _estimate(x, y, weights, names, variant):
    """Cache small coefficient sets by actual training contents, never by year alone."""
    import numpy as np

    digest = sha256()
    for array in (x, y, weights):
        digest.update(array)
    key = (tuple(names), variant, digest.digest())
    if key in _CACHE:
        return deepcopy(_CACHE[key])
    w = weights / weights.sum()
    mu = w @ x
    sd = np.sqrt(w @ ((x - mu) ** 2))
    sd[sd < 1e-9] = 1
    z = np.clip((x - mu) / sd, -4, 4)
    intercept, beta = _ridge(z, y, w, 0.1)
    curve = np.zeros_like(beta)
    profiles = {"all": beta.tolist()}
    if variant == "blend":
        # A piecewise linear response (bend at the mean) plus a different
        # slope by setup. Every setup borrows the common linear forecast.
        ids = [names.index(k) for k in KINDS] if set(KINDS) <= set(names) else []
        p = w @ x[:, ids]
        terms = [np.abs(z)] + [z * (x[:, j : j + 1] - m) for j, m in zip(ids, p)]
        residual = y - (intercept + z @ beta)
        base, changes = _ridge(np.column_stack(terms), residual, w, 0.25)
        intercept += 0.5 * base
        changes = 0.5 * changes.reshape(len(terms), len(beta))
        curve = changes[0]
        if ids:
            # Absorb all the centered interactions into one coefficient
            # vector per pattern, for fast and inspectable online use.
            common = beta - p @ changes[1:]
            profiles = {k: (common + b).tolist() for k, b in zip(KINDS, changes[1:])}
    params = dict(
        mean=mu.tolist(),
        scale=sd.tolist(),
        intercept=intercept,
        curve=curve.tolist(),
        profiles=profiles,
    )
    if len(_CACHE) >= 16:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = deepcopy(params)
    return params


def _batch(params, names, x):
    import numpy as np

    z = np.clip((x - params["mean"]) / params["scale"], -4, 4)
    out = params["intercept"] + np.abs(z) @ params["curve"]
    for kind, beta in params["profiles"].items():
        if kind == "all":
            out += z @ beta
        else:
            active = x[:, names.index(kind)] == 1
            out[active] += z[active] @ beta
    return out


def _calibrate(predicted, y, weights):
    """Shrink the slope, center the calibrated predictions on the prior payoff mean."""
    import numpy as np

    w = weights / weights.mean()
    center = np.average(predicted, weights=w)
    actual = np.average(y, weights=w)
    u = predicted - center
    slope = float(np.clip((12.5 + (u * w) @ (y - actual)) / (25 + (u * w) @ u), 0, 1))
    return float(actual - slope * center), slope


def _training(rows, days, year):
    import numpy as np

    cutoff = f"{year:04d}-01-01"
    calendar = [d for d in days if "2020-01-01" <= d < cutoff]
    scheduled = set(calendar)
    if len(scheduled) != len(calendar) or any(
        date.fromisoformat(d).isoformat() != d for d in calendar
    ):
        raise ValueError("Expected distinct ISO session dates")
    # Discard future rows before reading any market input, label or feature name.
    prior = sorted((r for r in rows if "2020-01-01" <= r["date"] < cutoff), key=lambda r: r["date"])
    if not prior or prior[0]["date"][:4] != "2020":
        raise ValueError("Need resolved 2020 training events")
    if any(not {"risk", "features", "gross", "cost"} <= r.keys() for r in prior):
        raise ValueError("Supply resolved attempts and zero-payoff cancellations only")
    counts = Counter(r["date"] for r in prior)
    if not counts.keys() <= scheduled:
        raise ValueError("Training event outside the supplied session calendar")
    names = sorted(prior[0]["features"])
    schema = set(names)
    if not names or any(not isinstance(k, str) or not k for k in names):
        raise ValueError("Expected named features")
    if any(r["features"].keys() != schema for r in prior):
        raise ValueError("Feature schema changed")
    x = np.array([[r["features"][k] for k in names] for r in prior], dtype=float)
    risk, gross, cost = np.array([(r["risk"], r["gross"], r["cost"]) for r in prior], float).T
    if (
        not all(np.isfinite(a).all() for a in (x, risk, gross, cost))
        or (risk <= 0).any()
        or (cost < 0).any()
        or ((cost == 0) & (gross != 0)).any()
    ):
        raise ValueError("Invalid training features, risk, gross payoff or cost")
    if set(KINDS) <= schema:
        flags = x[:, [names.index(k) for k in KINDS]]
        if not np.isin(flags, (0, 1)).all() or not (flags.sum(axis=1) == 1).all():
            raise ValueError("Expected exactly one active setup")
    weights = np.array([counts[r["date"]] ** -0.5 for r in prior])
    years = np.array([int(r["date"][:4]) for r in prior])
    return names, years, x, (gross / risk).clip(-4, 4), risk, cost, weights, counts, scheduled


def fit(rows: list[dict], days: list[str], year: int, *, variant="blend") -> dict:
    """Fit a JSON model for year using only completed prior sessions.

    Supply resolved attempts before portfolio selection, including zero-cost
    cancellations. Supply all scheduled days, including days with no events.
    """
    import numpy as np
    from threadpoolctl import threadpool_limits

    if not isinstance(year, int) or not 2022 <= year <= 9999 or variant not in ("blend", "linear"):
        raise ValueError("Expected a forecast year from 2022 and variant blend or linear")
    names, years, x, y, risk, costs, w, counts, scheduled = _training(rows, days, year)
    start = int(years.searchsorted(2021))
    if start == len(years) or years[start] != 2021:
        raise ValueError("Need resolved 2021 calibration events")
    raw = np.empty(len(years) - start)
    folds = []
    with threadpool_limits(limits=1, user_api="blas"):
        for fold in range(2021, year):
            i, j = map(int, years.searchsorted([fold, fold + 1]))
            folds.append(dict(year=fold, train=i, scored=j - i))
            if j > i:
                params = _estimate(x[:i], y[:i], w[:i], names, variant)
                raw[i - start : j - start] = _batch(params, names, x[i:j])
        params = _estimate(x, y, w, names, variant)
        a, b = _calibrate(raw, y[start:], w[start:])
        cost = float(np.average(costs, weights=w))
        rank = ((a + b * raw) * risk[start:] - cost) / risk[start:]
    # Select by the prior score distribution only. No within-day ranking.
    days_calibrated = sum(d >= "2021-01-01" for d in scheduled)
    k = min(len(rank), round(PER_DAY * days_calibrated))
    threshold = float(np.partition(rank, len(rank) - k)[-k])
    return dict(
        version=VERSION,
        year=year,
        asof=max(counts),
        variant=variant,
        features=names,
        n_train=len(years),
        n_calibration=len(raw),
        calibration_days=days_calibrated,
        calibration_ranked=int((rank >= threshold).sum()),
        target_per_day=PER_DAY,
        folds=folds,
        params=params,
        cal_intercept=a,
        cal_slope=b,
        cost=cost,
        threshold=threshold,
    )


def _terms(model, features, risk):
    if model["version"] != VERSION or not isfinite(risk) or risk <= 0:
        raise ValueError("Invalid Model 2 version or decision risk")
    names = model["features"]
    if len(features) != len(names):
        raise ValueError("Unexpected feature schema")
    params = model["params"]
    profiles = params["profiles"]
    try:
        kind = "all"
        if all(k in features for k in KINDS):
            active = [k for k in KINDS if features[k] == 1]
            if len(active) != 1 or any(features[k] not in (0, 1) for k in KINDS):
                raise ValueError("Expected exactly one active setup")
            kind = active[0]
        beta = profiles["all"] if "all" in profiles else profiles[kind]
        terms = []
        for k, m, sd, a, b in zip(
            names, params["mean"], params["scale"], beta, params["curve"], strict=True
        ):
            value = float(features[k])
            if not isfinite(value):
                raise ValueError("Nonfinite feature")
            z = (value - m) / sd
            z = -4.0 if z < -4 else 4.0 if z > 4 else z
            terms.append(z * a + abs(z) * b)
        return terms
    except (KeyError, TypeError) as exc:
        raise ValueError("Unexpected feature schema or value") from exc


def score(model: dict, features: dict, risk: float) -> dict:
    """Score one event. Money is in USD, rank and threshold in units of decision risk."""
    risk = float(risk)
    raw = model["params"]["intercept"] + fsum(_terms(model, features, risk))
    gross_r = model["cal_intercept"] + model["cal_slope"] * raw
    gross = gross_r * risk
    net = gross - model["cost"]
    if not isfinite(net):
        raise ValueError("Nonfinite forecast")
    rank = net / risk
    ranked = rank >= model["threshold"]
    return dict(
        gross=gross,
        cost=model["cost"],
        net=net,
        rank=rank,
        threshold=model["threshold"],
        ranked=ranked,
        eligible=ranked and net > 0,
        raw_r=raw,
        gross_r=gross_r,
    )


def explain(model: dict, features: dict, risk: float) -> dict:
    """Additive USD decomposition. Assign each pattern interaction to its input feature."""
    risk = float(risk)
    terms = _terms(model, features, risk)
    scale = risk * model["cal_slope"]
    return dict(
        baseline=risk * model["cal_intercept"] + scale * model["params"]["intercept"],
        contributions={k: scale * v for k, v in zip(model["features"], terms)},
        cost=model["cost"],
    )


def save(model: dict, path: Path) -> None:
    """Save plain JSON to a new file. A model can also be serialized with json.dumps."""
    text = json.dumps(model, indent=2, allow_nan=False)
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")


def load(path: Path) -> dict:
    """Load coefficients and calibration parameters without deserializing executable code."""
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        names = model["features"]
        p = model["params"]
        expected = (
            set(KINDS) if model["variant"] == "blend" and set(KINDS) <= set(names) else {"all"}
        )
        vectors = [p["mean"], p["scale"], p["curve"], *p["profiles"].values()]
        values = [
            p["intercept"],
            model["cal_intercept"],
            model["cal_slope"],
            model["cost"],
            model["threshold"],
        ]
        if (
            model["version"] != VERSION
            or model["variant"] not in ("blend", "linear")
            or not names
            or len(set(names)) != len(names)
            or any(not isinstance(k, str) or not k for k in names)
            or set(p["profiles"]) != expected
            or any(len(v) != len(names) or not all(map(isfinite, v)) for v in vectors)
            or min(p["scale"]) <= 0
            or not all(map(isfinite, values))
            or model["cost"] < 0
            or not 0 <= model["cal_slope"] <= 1
        ):
            raise ValueError("Invalid Model 2 parameters")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed Model 2 file") from exc
    return model
