"""Exploratory standardized SPY forecasts. Targets follow the decision by six seconds."""

from math import fsum

import numpy as np

from .sp_evaluate import paired_mse
from .sp_intraday import BP, GRID
from .sp_study import money

NAMES = ("SPY and levels", "+ ES and NQ", "+ Open interest", "Combined model")


def fit(x, y, names):
    if (
        not len(x)
        or y.shape != (len(x),)
        or x.shape[1] != len(names)
        or not (np.isfinite(x).all() and np.isfinite(y).all())
    ):
        raise ValueError("Need complete training data and feature names")
    center = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-10] = 1
    z = np.clip((x - center) / scale, -5, 5)
    zmean = z.mean(axis=0)
    z -= zmean
    target = np.clip(y, -4, 4)
    coef = np.linalg.solve(
        z.T @ z + 0.01 * len(x) * np.eye(z.shape[1]), z.T @ (target - target.mean())
    )
    return dict(
        features=names,
        mean=center.tolist(),
        scale=scale.tolist(),
        coef=coef.tolist(),
        intercept=float(target.mean() - zmean @ coef),
        version="spy-seconds-ridge-1",
    )


def predict(model, x, sigma):
    if model.get("version") != "spy-seconds-ridge-1" or x.shape != (
        len(sigma),
        len(model["features"]),
    ):
        raise ValueError("Incorrect seconds model or input dimensions")
    scale = np.asarray(model["scale"])
    if (scale <= 0).any() or (sigma <= 0).any():
        raise ValueError("Nonpositive scale")
    z = np.clip((x - model["mean"]) / scale, -5, 5)
    score = (model["intercept"] + z @ model["coef"]) * sigma
    if not (np.isfinite(score).all() and np.isfinite(x).all()):
        raise ValueError("Nonfinite forecast inputs or values")
    return score


def evaluate(panel, calendar):
    from threadpoolctl import threadpool_limits

    from .sp_sec_sim import simulate

    dates, matrix, groups, skipped = panel
    px = matrix[:, :7]
    x = matrix[:, 7:]
    sigma = px[:, 2]
    gross = BP * np.log(px[:, 4] / px[:, 3])
    train = (dates >= "2021") & (dates < "2023") & np.isfinite(gross)
    test = (dates >= "2023") & (dates < "2026")
    eligible = np.isfinite(gross[test])
    if train.sum() < 1000 or eligible.sum() < 1000 or len(calendar) != 744:
        raise ValueError("Insufficient history for seconds comparison")
    d = dates[test]
    actual = gross[test][eligible]
    previous = (actual / sigma[test][eligible]) ** 2
    names = []
    models = {}
    rows = []
    ledger = []
    missing = []
    forecasts = []
    for label, features in zip(NAMES, groups, strict=True):
        names = names + features
        width = len(names)
        with threadpool_limits(limits=1):
            model = fit(x[train, :width], gross[train] / sigma[train], names)
            score = predict(model, x[test, :width], sigma[test])
        models[label] = model
        forecasts.append(score)
        errors = actual - score[eligible]
        loss = (errors / sigma[test][eligible]) ** 2
        delta = previous - loss
        previous = loss
        results = {}
        for scenario, extra in (
            ("base", {}),
            ("stressed", {"friction": 0.02}),
            ("delayed", {"delayed": True}),
        ):
            daily, completed, gaps = simulate(calendar, d, px[test], score, **extra)
            results[scenario] = money(fsum(daily.values()))
            if results[scenario] != money(fsum(tr["net"] for tr in completed)):
                raise ValueError("SPY ledger disagrees with simulated daily returns")
            missing.extend([dict(model=label, scenario=scenario, **tr) for tr in gaps])
            if scenario == "base":
                main = daily
                trades = completed
                ledger.extend([dict(model=label, **tr) for tr in trades])
        rows.append(
            dict(
                name=label,
                rmse=float(np.sqrt(np.mean(errors**2))),
                improvement=float(delta.mean()) if label != NAMES[0] else 0.0,
                interval=paired_mse(d[eligible], delta) if label != NAMES[0] else [0, 0],
                normalized_mse=float(loss.mean()),
                trades=len(trades),
                net=results["base"],
                gross=money(fsum(tr["gross"] for tr in trades)),
                stressed=results["stressed"],
                delayed=results["delayed"],
                unresolved=sum(tr["model"] == label for tr in missing),
                years={
                    str(y): money(fsum(v for k, v in main.items() if k.startswith(str(y))))
                    for y in range(2023, 2026)
                },
                daily_interval=paired_mse(np.array(list(main)), np.array(list(main.values()))),
            )
        )
    full = rows[-1]
    zero = float(np.sqrt(np.mean(actual**2)))
    checks = {
        "Lower raw error than a zero forecast": full["rmse"] < zero,
        "Incremental gamma improvement at 95% confidence": full["interval"][0] > 0,
        "All three years profitable": min(full["years"].values()) > 0,
        "Positive after extra price friction": full["stressed"] > 0,
        "Positive after added delay": full["delayed"] > 0,
        "Positive lower bound for daily net": full["daily_interval"][0] > 0,
        "All selected trades accounted for": full["unresolved"] == 0,
    }
    notes = [
        "These years were already used in earlier studies. Every model uses the same clocks. The combined model is exploratory, even if profitable.",
        f"Fitted on {int(train.sum()):,} observations in 2021–22. Of {len(d):,} decision clocks in 2023–25, {int((~eligible).sum()):,} had a missing forward price. Only observed returns enter errors. A missing selected fill stops that day.",
        "SPY price action, volume, round strikes and volatility form the first model. The next adds S&P and Nasdaq futures. The two remaining layers add strike concentrations by open interest, then gamma and wall movement.",
        "Nearer strikes receive more weight. Distances use expected one-minute volatility. A positive step means a reduction in volatility-scaled squared error. Intervals use three-month blocks.",
        "Look back five minutes, decide every 90 seconds and wait six seconds before a simulated entry. Exit 60 seconds after the scheduled entry. Both prices use the next observation within six seconds. Last prices cannot establish fills.",
        "100 simulated shares. Up to five attempts per day. A realized daily loss of USD 100 stops further entries. The loss can exceed that threshold. Stress doubles one cent per fill and delay adds three seconds to both scheduled times, separately.",
        "An identical timestamp cannot establish simultaneous price updates or a lead between markets. Stale marks, contract rolls, fees and the absence of bid and ask prices limit the interpretation.",
    ]
    summary = dict(
        status="Exploratory",
        decisions=len(d),
        observed_days=len(set(d.tolist())),
        days=len(calendar),
        coverage=len(d) / (len(calendar) * len(GRID)),
        no_change_rmse=zero,
        models=rows,
        notes=notes,
        daily=main,
        checks=checks,
        skipped=skipped,
        missing_outcomes=int((~eligible).sum()),
        train_rows=int(train.sum()),
        unresolved=missing,
    )
    return summary, ledger, models, np.column_stack(forecasts)


def explain(panel, models, ledger):
    """Decompose the final model's actual forecast. A contribution is not a causal effect."""
    dates, matrix, groups, _ = panel
    model = models[NAMES[-1]]
    if model["features"] != sum(groups, []):
        raise ValueError("Feature schema differs from fitted seconds model")
    seen = {(t["date"], t["time"]): t for t in ledger if t["model"] == NAMES[-1]}
    rows = []
    last = 0
    for key, trade in seen.items():
        h, m, s = map(int, key[1].split(":"))
        t = 3600 * h + 60 * m + s - 34200
        if last >= len(dates) or dates[last] != key[0]:
            last = int(dates.searchsorted(key[0]))
        while last < len(dates) and dates[last] == key[0] and matrix[last, 0] < t:
            last += 1
        if last >= len(dates) or dates[last] != key[0] or matrix[last, 0] != t:
            raise ValueError("Trade without a forecast")
        x = matrix[last, 7:]
        sigma = matrix[last, 2]
        contributions = np.clip((x - model["mean"]) / model["scale"], -5, 5) * model["coef"] * sigma
        k = 0
        effects = dict(intercept_bp=model["intercept"] * sigma)
        for label, group in zip(("levels", "futures", "oi", "gamma"), groups, strict=True):
            effects[label + "_bp"] = float(contributions[k : k + len(group)].sum())
            k += len(group)
        if abs(fsum(effects.values()) - trade["forecast_bp"]) > 1e-9:
            raise ValueError("Contributions do not sum to forecast")
        rows.append(dict(**trade, sigma_bp=sigma, **effects))
    return rows
