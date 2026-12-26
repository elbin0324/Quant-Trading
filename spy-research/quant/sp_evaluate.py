"""One locked evaluation of the price, open-interest and gamma models."""

from collections import Counter
from math import fsum

import numpy as np

from .sp_setup import clock
from .sp_study import SIZE, money, spy_cash

NAMES = ("Price and volume", "+ Open interest", "+ Gamma walls", "+ Signed scenario")


def edge_required(spot, side):
    # Reference sale price known at decision time. Account for direction.
    return abs(spy_cash(spot, spot, side)["net"]) + 1.0


def simulate(days, dates, prices, score, friction=0.01):
    """Signal uses only the spot and prediction. Entry and exit price are read later."""
    daily = dict.fromkeys(days, 0.0)
    trades = []
    counts = Counter()
    for date, (t, spot, entry, exit_at), forecast in zip(dates, prices, score, strict=True):
        date = str(date)
        if counts[date] >= 5 or daily[date] <= -100:
            continue
        side = 1 if forecast > 0 else -1
        expected = abs(forecast) * spot * SIZE / 10000
        if expected < edge_required(spot, side):
            continue
        cash = spy_cash(entry, exit_at, side, friction)
        daily[date] = money(daily[date] + cash["net"])
        counts[date] += 1
        trades.append(
            dict(
                date=date,
                time=clock(int(t)),
                entry_time=clock(int(t + 1)),
                exit_time=clock(int(t + 4)),
                side=side,
                spot=float(spot),
                enter_minute=int(t + 1),
                exit_minute=int(t + 4),
                forecast_bp=float(forecast),
                **cash,
            )
        )
    return daily, trades


def paired_mse(dates, delta):
    """Three-month circular blocks on identical events. Never treat windows as IID."""
    d = dates.astype("datetime64[M]")
    month = (d - np.datetime64("2023-01", "M")).astype(int)
    counts = np.bincount(month, minlength=36)
    totals = np.bincount(month, weights=delta, minlength=36)
    rng = np.random.default_rng(37517)
    indices = ((rng.integers(36, size=(5000, 12, 1)) + np.arange(3)) % 36).reshape(-1, 36)
    den = counts[indices].sum(axis=1)
    valid = den > 0
    if valid.sum() < 4750:
        raise ValueError("Insufficient month coverage for SPY model comparison")
    return np.quantile(totals[indices].sum(axis=1)[valid] / den[valid], [0.025, 0.975]).tolist()


def evaluation(panel, calendar):
    from .sp_predict import fit, predict

    dates, mat, groups, examples, audit, skipped = panel
    x, px = mat[:, 4:], mat[:, :4]
    y = 10000 * (px[:, 3] / px[:, 2] - 1)
    train = dates < "2020"
    valid = (dates >= "2020") & (dates < "2023")
    test = dates >= "2023"
    if min(train.sum(), valid.sum(), test.sum()) < 1000:
        raise ValueError("Need observations in all three prespecified periods")
    if len(calendar) != 744:
        raise ValueError("Expected the complete 2023–25 test calendar")
    descriptions = []
    predictions = []
    fitted = []
    losses = []
    ledger = []
    names = []
    for label, columns in zip(NAMES, groups, strict=True):
        names = names + columns
        model = fit(x[train, : len(names)], y[train], names)
        fitted.append(model)
        val_score = predict(model, x[valid, : len(names)])
        validation_rmse = float(np.sqrt(np.mean((val_score - y[valid]) ** 2)))
        score = predict(model, x[test, : len(names)])
        predictions.append(score)
        mse = (score - y[test]) ** 2
        losses.append(mse)
        improvement = losses[0] - mse
        daily, trades = simulate(calendar, dates[test], px[test], score)
        stressed, _ = simulate(calendar, dates[test], px[test], score, friction=0.02)
        ledger.extend([{"model": label, **t} for t in trades])
        months = len({t["date"][:7] for t in trades})
        descriptions.append(
            dict(
                name=label,
                rmse=float(np.sqrt(mse.mean())),
                validation_rmse=validation_rmse,
                improvement=float(improvement.mean()),
                interval=paired_mse(dates[test], improvement),
                trades=len(trades),
                months=months,
                net=money(fsum(daily.values())),
                gross=money(fsum(t["gross"] for t in trades)),
                daily_interval=paired_mse(np.array(list(daily)), np.array(list(daily.values())))
                if trades
                else None,
                years={
                    str(year): money(fsum(v for k, v in daily.items() if k.startswith(str(year))))
                    for year in range(2023, 2026)
                },
                stressed=money(fsum(stressed.values())),
            )
        )
    full = descriptions[2]
    conditional = losses[1] - losses[2]
    full["vs_oi"] = float(conditional.mean())
    full["vs_oi_interval"] = paired_mse(dates[test], conditional)
    coverage = float(test.sum()) / (71 * len(calendar))
    checks = {
        "Lower error than price controls at 95% confidence": full["interval"][0] > 0,
        "Lower error than open interest at 95% confidence": full["vs_oi_interval"][0] > 0,
        "At least 50 simulated trades": full["trades"] >= 50,
        "Active in at least 18 months": full["months"] >= 18,
        "Profitable each year": min(full["years"].values()) > 0,
        "Survives double price friction": full["stressed"] > 0,
        "At least 90% of windows observed": coverage >= 0.9,
        "All test outcomes resolved": bool(np.isfinite(y[test]).all()),
        "Positive daily lower bound": bool(
            full["daily_interval"] and full["daily_interval"][0] > 0
        ),
    }
    enough = full["trades"] >= 50 and full["months"] >= 18 and coverage >= 0.9
    status = (
        "Inconclusive"
        if not enough
        else "Further paper testing"
        if all(checks.values())
        else "Reject"
    )
    decisions = int(test.sum())
    by_date = Counter()
    for item in ledger:
        if item["model"] == NAMES[2]:
            by_date[item["date"]] += item["net"]
    concentration = None
    if by_date:
        date = max(by_date, key=by_date.get)
        concentration = dict(
            date=date,
            net=money(by_date[date]),
            active_days=len(by_date),
            without=money(full["net"] - by_date[date]),
        )
    notes = [
        f"Trained on {int(train.sum()):,} windows in 2015–19. Validation used 2020–22. All four "
        f"forecasts share {decisions:,} decisions across 2023–25, or {coverage:.1%} of scheduled windows.",
        "Each decision forecasts the next three-minute SPY return after a one-minute delay. "
        "100 simulated shares require predicted gains above costs plus USD 1. A day ends after five trades or USD 100 of realized losses.",
        "A wall is the strike with the most estimated gamma on that side. Open interest and implied volatility come from the prior full session. Only time and spot change intraday.",
        "Long calls and long puts both have positive gamma. The signed scenario subtracts put exposure from call exposure. Public positions cannot identify dealers or their trades.",
        f"The gamma model changed test squared error versus open interest by {full['vs_oi']:+.4f} bp² "
        f"(positive means improvement). The 95% interval spans {full['vs_oi_interval'][0]:+.4f} to {full['vs_oi_interval'][1]:+.4f} bp².",
        "Each example is the first eligible day of a quarter. Bars display selected strikes. Totals include all modeled strikes. These are simulations on end-of-day options snapshots.",
    ]
    if concentration:
        notes.append(
            f"The largest day was {date} at USD {concentration['net']:+,.2f}. "
            f"Removing it leaves USD {concentration['without']:+,.2f} net. "
            "This sensitivity check was added after reviewing the results."
        )
    summary = dict(
        status=status,
        concentration=concentration,
        days=len(set(dates[test].tolist())),
        decisions=decisions,
        models=descriptions,
        checks=checks,
        notes=notes,
        dates=examples,
        coverage=coverage,
        audit=audit,
        skipped=skipped,
        train_rows=int(train.sum()),
        validation_rows=int(valid.sum()),
        no_change_rmse=float(np.sqrt(np.mean(y[test] ** 2))),
    )
    return summary, ledger, fitted, np.column_stack(predictions)
