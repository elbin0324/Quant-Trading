"""Select between following and fading a confirmed event. See docs/m2-fit.md."""

import json
from math import fsum, isfinite
from pathlib import Path

from . import m2_fit as base

VERSION = "mes-event-paired-1"
CLOCKS = ("overnight", "cash")
GROUPS = tuple(f"{clock}_{band}" for clock in CLOCKS for band in range(3))
save = base.save


def _pairs(rows, days, year):
    import numpy as np

    data = []
    omitted = 0
    for row in rows:
        day = row["date"]
        if not "2020-01-01" <= day < f"{year}-01-01":
            continue
        follow, fade = row["follow"], row["fade"]
        if "unresolved" in (follow.get("reason"), fade.get("reason")):
            omitted += 1
            continue
        if (
            follow["risk"] != fade["risk"]
            or follow["cost"] != fade["cost"]
            or not isfinite(fade["gross"])
            or (fade["cost"] == 0 and fade["gross"] != 0)
            or any(x.get("date", day) != day for x in (follow, fade))
        ):
            raise ValueError("Mismatched date, risk or payoff on the paired paths")
        data.append(
            dict(
                date=day,
                features=row["features"],
                risk=follow["risk"],
                cost=follow["cost"],
                gross=follow["gross"],
                reverse=fade["gross"],
            )
        )
    data.sort(key=lambda r: r["date"])
    names, years, x, _, risk, costs, w, counts, schedule = base._training(data, days, year)
    if "cash_hours" not in names or not np.isin(x[:, names.index("cash_hours")], (0, 1)).all():
        raise ValueError("Expected a binary cash_hours feature")
    # The two independent wider-stop paths can have very different exit times.
    payoff = np.array([(r["gross"], r["reverse"]) for r in data], dtype=float)
    payoff = np.clip(payoff / risk[:, None], -8, 8)
    return names, years, x, payoff, risk, costs, w, counts, schedule, omitted


def _estimate(x, payoff, w, clock):
    import numpy as np

    w = w / w.mean()
    norm = w / w.sum()
    mu = norm @ x
    sd = np.sqrt(norm @ (x - mu) ** 2)
    sd[sd < 1e-9] = 1
    z = np.clip((x - mu) / sd, -4, 4)
    design = np.column_stack((z, (x[:, clock] - mu[clock])[:, None] * z))
    direction = (payoff[:, 0] - payoff[:, 1]) / 2
    common = payoff.mean(axis=1)
    intercept, beta = base._ridge(design, direction, norm, 0.1)
    rms = float(np.sqrt(norm @ (intercept + design @ beta) ** 2))
    first, shifts = np.split(beta, 2)
    profiles = {}
    for i, name in enumerate(CLOCKS):
        weights = w * (x[:, clock] == i)
        profiles[name] = dict(
            beta=(first + (i - mu[clock]) * shifts).tolist(),
            common=float((weights @ common + 100 * (norm @ common)) / (weights.sum() + 100)),
        )
    return dict(
        intercept=intercept,
        mean=mu.tolist(),
        scale=sd.tolist(),
        direction_scale=max(rms, 0.02),
        profiles=profiles,
    )


def _batch(params, x, clock):
    import numpy as np

    z = np.clip((x - params["mean"]) / params["scale"], -4, 4)
    d, c = np.empty(len(x)), np.empty(len(x))
    for i, name in enumerate(CLOCKS):
        selected = x[:, clock] == i
        profile = params["profiles"][name]
        d[selected] = params["intercept"] + z[selected] @ profile["beta"]
        c[selected] = profile["common"]
    return d, c


def _cut(values, fraction):
    import numpy as np

    k = min(len(values), max(1, round(fraction * len(values))))
    return float(np.partition(values, len(values) - k)[-k])


def _group(cash, risk):
    return GROUPS[3 * int(cash) + int(risk > 15) + int(risk > 30)]


def fit(paired_rows: list[dict], days: list[str], year: int) -> dict:
    """Train on paired attempts before the forecast year, with annual out-of-fold calibration."""
    import numpy as np
    from threadpoolctl import threadpool_limits

    if not isinstance(year, int) or not 2022 <= year <= 9999:
        raise ValueError("Expected a forecast year from 2022")
    names, years, x, y, risk, costs, w, counts, scheduled, omitted = _pairs(paired_rows, days, year)
    start = int(years.searchsorted(2021))
    if start == len(years) or years[start] != 2021:
        raise ValueError("Need 2021 calibration pairs")
    clock = names.index("cash_hours")
    raw, chosen, strength = np.empty((3, len(years) - start))
    folds = []
    with threadpool_limits(limits=1, user_api="blas"):
        for fold in range(2021, year):
            i, j = map(int, years.searchsorted([fold, fold + 1]))
            folds.append(dict(year=fold, train=i, scored=j - i))
            if i == j:
                continue
            params = _estimate(x[:i], y[:i], w[:i], clock)
            d, c = _batch(params, x[i:j], clock)
            span = slice(i - start, j - start)
            raw[span] = c + np.abs(d)
            # Never select a side using observed outcomes.
            chosen[span] = np.where(d < 0, y[i:j, 1], y[i:j, 0])
            strength[span] = np.abs(d) / params["direction_scale"]
        params = _estimate(x, y, w, clock)
        a, b = base._calibrate(raw, chosen, w[start:])
        cost = float(np.average(costs, weights=w))
    rank = ((a + b * raw) * risk[start:] - cost) / risk[start:]
    n_days = sum(d >= "2021-01-01" for d in scheduled)
    fraction = min(1, base.PER_DAY * n_days / len(raw))
    threshold = _cut(rank, fraction)
    # Comparator only. Equal selection fractions across time and risk groups
    # avoid assigning the whole activity budget to high-volatility sessions.
    labels = np.array([_group(c, r) for c, r in zip(x[start:, clock], risk[start:])])
    thresholds = {}
    for group in GROUPS:
        group_strength = strength[labels == group]
        pooled = len(group_strength) < 100
        cut = _cut(strength if pooled else group_strength, fraction)
        thresholds[group] = dict(
            threshold=cut,
            pooled=pooled,
            n=len(group_strength),
            ranked=int(((group_strength >= cut) & (group_strength > 0)).sum()),
        )
    return dict(
        version=VERSION,
        year=year,
        asof=max(counts),
        variant="two",
        features=names,
        n_train=len(years),
        n_omitted=omitted,
        n_calibration=len(raw),
        calibration_days=n_days,
        calibration_ranked=int((rank >= threshold).sum()),
        target_per_day=base.PER_DAY,
        folds=folds,
        params=params,
        cal_intercept=a,
        cal_slope=b,
        cost=cost,
        threshold=threshold,
        activity_cutoffs=thresholds,
    )


def _terms(model, features, risk):
    if model["version"] != VERSION or not isfinite(risk) or risk <= 0:
        raise ValueError("Invalid paired model version or widened risk")
    names = model["features"]
    if len(features) != len(names) or features.get("cash_hours") not in (0, 1):
        raise ValueError("Invalid features or cash session flag")
    cash = int(features["cash_hours"])
    params = model["params"]
    profile = params["profiles"][CLOCKS[cash]]
    terms = []
    for k, m, sd, beta in zip(names, params["mean"], params["scale"], profile["beta"], strict=True):
        if k not in features or not isfinite(features[k]):
            raise ValueError("Missing or nonfinite feature")
        z = (float(features[k]) - m) / sd
        terms.append(beta * (-4 if z < -4 else 4 if z > 4 else z))
    return terms, profile["common"], params["intercept"] + fsum(terms), _group(cash, risk)


def score(model: dict, features: dict, risk: float) -> dict:
    """Supply the original setup features and the widened dollar risk for both paths."""
    risk = float(risk)
    _, common, d, group = _terms(model, features, risk)
    raw = common + abs(d)
    gross_r = model["cal_intercept"] + model["cal_slope"] * raw
    gross = gross_r * risk
    net = gross - model["cost"]
    if not isfinite(net):
        raise ValueError("Nonfinite paired forecast")
    rank = net / risk
    ranked = rank >= model["threshold"]
    strength = abs(d) / model["params"]["direction_scale"]
    cut = model["activity_cutoffs"][group]["threshold"]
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
        fade=d < 0,
        direction_r=d,
        common_r=common,
        activity=strength > 0 and strength >= cut,
        activity_rank=strength,
        activity_threshold=cut,
        activity_group=group,
    )


def explain(model: dict, features: dict, risk: float) -> dict:
    """USD decomposition conditional on chosen direction and session."""
    risk = float(risk)
    terms, common, d, _ = _terms(model, features, risk)
    scale = risk * model["cal_slope"]
    sign = -1 if d < 0 else 1
    return dict(
        baseline=risk * model["cal_intercept"]
        + scale * (common + sign * model["params"]["intercept"]),
        contributions={k: scale * sign * v for k, v in zip(model["features"], terms)},
        cost=model["cost"],
    )


def load(path: Path) -> dict:
    """Load a portable paired model without deserializing code."""
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        names, p = model["features"], model["params"]
        vectors = [p["mean"], p["scale"], *(p["profiles"][k]["beta"] for k in CLOCKS)]
        limits = [model["activity_cutoffs"][k]["threshold"] for k in GROUPS]
        values = [
            p["intercept"],
            p["direction_scale"],
            model["cal_intercept"],
            model["cal_slope"],
            model["cost"],
            model["threshold"],
            *(p["profiles"][k]["common"] for k in CLOCKS),
        ]
        if (
            model["version"] != VERSION
            or model["variant"] != "two"
            or "cash_hours" not in names
            or len(set(names)) != len(names)
            or any(not isinstance(k, str) or not k for k in names)
            or any(len(v) != len(names) or not all(map(isfinite, v)) for v in vectors)
            or min(p["scale"]) <= 0
            or not all(map(isfinite, values + limits))
            or min(limits) < 0
            or p["direction_scale"] <= 0
            or model["cost"] < 0
            or not 0 <= model["cal_slope"] <= 1
        ):
            raise ValueError("Invalid paired model parameters")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed paired model file") from exc
    return model
