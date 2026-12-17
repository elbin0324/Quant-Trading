"""Pre-specified SPY evaluation. P&L is in USD, including zero-trade sessions."""

from collections import defaultdict
from math import fsum, isclose, isfinite
from random import Random
from statistics import quantiles, stdev


def _money(value):
    amount = float(value)
    if not isfinite(amount):
        raise ValueError("Non-finite dollar amount")
    return amount


def _months(daily):
    days = defaultdict(list)
    for date in sorted(daily):
        days[date[:7]].append(_money(daily[date]))
    return {month: (fsum(values), len(values)) for month, values in days.items()}


def _draws(months, horizon):
    """Draw whole months, weighting each sampled day equally irrespective of month length."""
    # Sorted months and a local fixed seed give net and paired the same resample indices.
    rng = Random(37517)
    blocks = list(months.values())
    means = []
    for _ in range(10_000):
        amounts, counts = zip(*rng.choices(blocks, k=horizon))
        means.append(fsum(amounts) / sum(counts))
    return means


def _interval(months):
    if not months:
        return None
    # Inclusive linear interpolation at the 2.5th and 97.5th percentiles.
    cuts = quantiles(_draws(months, len(months)), n=40, method="inclusive")
    return [cuts[0], cuts[-1]]


def mde(validation_daily: dict[str, float]) -> float | None:
    """Approximate 80%-power effect in USD/day for 36 months at two-sided 5% size."""
    months = _months(validation_daily)
    if len(months) < 2:
        return None
    return 2.80 * stdev(_draws(months, 36))


def describe(
    daily: dict[str, float],
    trades: list[dict],
    paired: dict[str, float],
    stressed: float,
    unresolved: int,
    validation_daily: dict[str, float],
) -> dict:
    """Apply joint gates to one frozen rule. Drawdown is measured at day-end from zero."""
    if daily.keys() != paired.keys():
        raise ValueError("Daily and paired calendars differ")
    stressed = _money(stressed)
    months = _months(daily)
    by_day = defaultdict(list)
    outcomes = []
    for trade in trades:
        if trade["date"] not in daily:
            raise ValueError("Trade outside test calendar")
        outcome = _money(trade["net"])
        by_day[trade["date"]].append(outcome)
        outcomes.append(outcome)

    equity = peak = drawdown = 0.0
    by_year = defaultdict(list)
    for date in sorted(daily):
        amount = float(daily[date])
        if not isclose(amount, fsum(by_day.get(date, ())), abs_tol=1e-6):
            raise ValueError(f"Daily result disagrees with trade ledger on {date}")
        by_year[date[:4]].append(amount)
        equity += amount
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)

    years = {year: round(fsum(values), 2) for year, values in by_year.items()}
    active_months = len({date[:7] for date in by_day})
    interval = _interval(months)
    paired_interval = _interval(_months(paired))
    checks = dict(
        net_lower_positive=interval is not None and interval[0] > 0,
        paired_lower_positive=paired_interval is not None and paired_interval[0] > 0,
        all_years_positive=bool(years) and min(years.values()) > 0,
        enough_trades=len(trades) >= 50,
        enough_active_months=active_months >= 18,
        stress_positive=stressed > 0,
        no_unresolved=unresolved == 0,
    )
    if not (checks["enough_trades"] and checks["enough_active_months"] and checks["no_unresolved"]):
        status = "Inconclusive"
    elif all(checks.values()):
        status = "Further paper testing"
    else:
        status = "Reject"

    n = len(trades)
    gross = fsum(_money(t["gross"]) for t in trades)
    net = round(fsum(years.values()), 2)
    gains = fsum(x for x in outcomes if x > 0)
    losses = -fsum(x for x in outcomes if x < 0)
    return dict(
        status=status,
        checks=checks,
        interval=interval,
        paired_interval=paired_interval,
        years=years,
        n_trades=n,
        n_days=len(daily),
        active_days=len(by_day),
        active_months=active_months,
        n_months=len(months),
        net=net,
        gross=gross,
        costs=round(gross - net, 2),
        mean_daily=net / len(daily) if daily else None,
        paired_mean_daily=fsum(paired.values()) / len(paired) if paired else None,
        net_per_trade=net / n if n else None,
        gross_per_trade=gross / n if n else None,
        drawdown=drawdown,
        profit_factor=gains / losses if losses else None,
        win_rate=sum(x > 0 for x in outcomes) / n if n else None,
        max_mae=max((_money(t["mae"]) for t in trades), default=0.0),
        peak_notional=max((_money(t["notional"]) for t in trades), default=0.0),
        worst_day=min(map(float, daily.values()), default=None),
        worst_month=min((amount for amount, _ in months.values()), default=None),
        stressed=stressed,
        unresolved=int(unresolved),
        mde=mde(validation_daily),
    )
