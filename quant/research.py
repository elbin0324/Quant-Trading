"""Chronological evaluation. The selection step never sees a test outcome."""

from dataclasses import replace
from random import Random
from statistics import mean, median

from .bars import simulate_day
from .forecast import fit
from .model import Settings, Trade
from .signals import MinuteSignal


def metrics(trades: list[Trade]) -> dict:
    """Currency fields in integer US cents except ratios and times."""
    net = peak = dd = wins = up = down = fees = 0
    for t in trades:
        net += t.net_cents
        peak = max(peak, net)
        dd = max(dd, peak - net)
        wins += t.net_cents > 0
        up += max(t.net_cents, 0)
        down += max(-t.net_cents, 0)
        fees += t.fees_cents
    return dict(
        trades=len(trades),
        net=net,
        fees=fees,
        gross=net + fees,
        drawdown=dd,
        wins=wins,
        profit_factor=round(up / down, 3) if down else None,
        median_seconds=median(t.seconds for t in trades) if trades else None,
    )


def bootstrap(daily, seed=37517, draws=5000):
    """Resample adjacent blocks of 5 sessions, wrapping around at the end."""
    rng = Random(seed)
    n = len(daily)
    if n < 5:
        raise ValueError("At least five sessions required")
    means = []
    for _ in range(draws):
        sample = []
        while len(sample) < n:
            i = rng.randrange(n)
            sample.extend(daily[(i + j) % n] for j in range(5))
        means.append(mean(sample[:n]))
    means.sort()
    return [round(means[int(p * (draws - 1))], 2) for p in (0.025, 0.975)]


def _fit(days):
    return fit([[b.close for b in bars] for bars in days.values()])


def _test(days, factory, settings, **kwargs):
    return [
        t
        for bars in days.values()
        for t in simulate_day(bars, settings, signal_factory=factory, **kwargs)
    ]


def _range(days):
    return [str(min(days)), str(max(days))]


def validate(dev, settings):
    dates = sorted(dev)
    folds = []
    pool = {"reversal": [], "ridge": []}
    for i in range(len(dates) - 21, len(dates), 7):
        train = {d: dev[d] for d in dates[:i]}
        window = {d: dev[d] for d in dates[i : i + 7]}
        forecasts = _fit(train)
        fold = dict(train=_range(train), test=_range(window))
        for name, factory in (("reversal", MinuteSignal), ("ridge", forecasts.signal)):
            trades = _test(window, factory, settings)
            pool[name].extend(trades)
            fold[name] = metrics(trades)
        folds.append(fold)
    summary = {k: metrics(v) for k, v in pool.items()}
    eligible = [k for k in pool if len(pool[k]) >= 20]
    winner = max(eligible, key=lambda k: summary[k]["net"], default="reversal")
    return winner, summary, folds


def evaluate(days, settings=Settings()):
    """The final 21 sessions are always reserved, even on a longer history."""
    dates = sorted(days)
    if len(dates) < 63:
        raise ValueError("Need at least 63 complete sessions in a single contract")
    dev = {d: days[d] for d in dates[:-21]}
    test = {d: days[d] for d in dates[-21:]}
    winner, validation, folds = validate(dev, settings)
    forecast = _fit(dev)
    factory = MinuteSignal if winner == "reversal" else forecast.signal
    trades = _test(test, factory, settings)
    daily = {str(d): 0 for d in test}
    for t in trades:
        # 09:30–16:00 New York always falls on the same UTC calendar date.
        daily[str(t.exit_ts.date())] += t.net_cents
    interval = bootstrap(list(daily.values()))
    cases = [
        ("No costs", replace(settings, bar_cost_ticks=0, fee_cents=0), {}),
        ("Double friction", replace(settings, bar_cost_ticks=2 * settings.bar_cost_ticks), {}),
        ("Wait one minute", settings, {"delay_bars": 1}),
        ("Reverse direction", settings, {"flip": True}),
        ("Target first", settings, {"stop_first": False}),
    ]
    stress = {"Base case": metrics(trades)}
    for label, costs, options in cases:
        stress[label] = metrics(_test(test, factory, costs, **options))
    stress["Stay flat"] = metrics([])
    checks = {
        "20 validation trades": validation[winner]["trades"] >= 20,
        "Profitable validation": validation[winner]["net"] > 0,
        "20 holdout trades": len(trades) >= 20,
        "Positive lower confidence bound": interval[0] > 0,
        "Survives double friction": stress["Double friction"]["net"] > 0,
        "Survives delayed entry": stress["Wait one minute"]["net"] > 0,
    }
    return (
        dict(
            strategy=winner,
            train=_range(dev),
            test=_range(test),
            sessions=len(days),
            folds=folds,
            validation=validation,
            daily=daily,
            interval=interval,
            checks=checks,
            audit=audit_entries(test, trades, settings),
            stress=stress,
            verdict="Further paper testing" if all(checks.values()) else "Reject",
        ),
        trades,
        forecast,
    )


def audit_entries(test, trades, settings):
    """Post-hoc direction diagnostic on the SAME entries, with no intrabar ordering."""
    from datetime import timedelta

    from .model import TICK_CENTS

    bars = {b.ts: b for day in test.values() for b in day}
    ambiguous = 0
    minutes = settings.max_hold_seconds // 60
    markouts = {i: [] for i in range(1, minutes + 1)}
    for t in trades:
        # Stop-first executions inside a minute are stamped at the following
        # boundary. A stop on an opening gap cannot satisfy this test.
        if t.reason == "stop":
            b = bars[t.exit_ts - timedelta(minutes=1)]
            lower, upper = sorted(
                (t.entry - t.side * settings.stop_ticks, t.entry + t.side * settings.target_ticks)
            )
            if b.ts >= t.entry_ts and lower < b.open < upper and b.low <= lower and b.high >= upper:
                ambiguous += 1
        for i in markouts:
            b = bars.get(t.entry_ts + timedelta(minutes=i))
            if b is not None:
                pnl = ((b.open - t.entry) * t.side - settings.bar_cost_ticks) * TICK_CENTS
                markouts[i].append(pnl - 2 * settings.fee_cents)
    return {
        "ambiguous": ambiguous,
        "mean_net_cents_at_open": {
            str(k): round(mean(v), 2) if v else None for k, v in markouts.items()
        },
        "counts": {str(k): len(v) for k, v in markouts.items()},
    }
