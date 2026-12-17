"""SPY setup accounting and fixed-horizon, same-event attribution."""

from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from math import fsum

import numpy as np

from .sp_setup import C, H, L, O, V, attempts, clock, context, decisions

SIZE = 100
START = "2023-01-01"
LABELS = {
    "net_lower_positive": "Daily net above zero at 95% confidence",
    "paired_lower_positive": "Excess over same-clock drift above zero at 95%",
    "all_years_positive": "Positive in each test year",
    "enough_trades": "At least 50 completed trades",
    "enough_active_months": "Active in 18 or more months",
    "stress_positive": "Survives an extra cent per fill",
    "no_unresolved": "All positions accounted for",
}


def money(x):
    return float(Decimal(str(round(float(x), 8))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def spy_cash(entry_open, exit_open, side, friction=0.01):
    """One fixed size across all years. Reference opens are independent of the fill model."""
    entry = round(float(entry_open) + side * friction, 6)
    exit_px = round(float(exit_open) - side * friction, 6)
    sale = exit_px if side > 0 else entry
    fee = money(2 + 0.02 + SIZE * (2 * 0.000003 + 0.0000206 * sale))
    gross = money(side * (exit_open - entry_open) * SIZE)
    impact = money(2 * friction * SIZE)
    return dict(
        entry=entry,
        exit=exit_px,
        gross=gross,
        fees=fee,
        impact=impact,
        net=money(gross - impact - fee),
        notional=money(entry * SIZE),
    )


def stale_wick(bars):
    up = bars[:, H] / np.maximum(bars[:, C], bars[:, O]) - 1
    down = 1 - bars[:, L] / np.minimum(bars[:, C], bars[:, O])
    return bool(np.any(np.maximum(up, down) > 0.01 + 1e-12))


def execute(day, bars, e, entry, exit_at, prior_bad=False, friction=0.01, signal=None):
    trade = spy_cash(bars[entry, O], bars[exit_at, O], e.side, friction)
    if e.side == 1:
        extreme = min(bars[entry:exit_at, L].min(), bars[exit_at, O])
    else:
        extreme = max(bars[entry:exit_at, H].max(), bars[exit_at, O])
    cost_mae = max(0, (trade["entry"] - extreme) * e.side + friction)
    if signal is None:
        signal = entry - 2
    return dict(
        **trade,
        date=day,
        side=e.side,
        level=e.level,
        price=e.price,
        trigger=e.trigger,
        rank=e.rank if e.push is not None and e.push <= signal else None,
        enter_minute=entry,
        exit_minute=exit_at,
        entry_time=clock(entry),
        exit_time=clock(exit_at),
        sweep=e.sweep,
        push=e.push if e.push is not None and e.push <= signal else None,
        retest=e.retest if e.retest is not None and e.retest <= signal else None,
        mae=money(cost_mae * SIZE),
        wick_warning=prior_bad or stale_wick(bars[: signal + 1]),
    )


def event_record(day, bars, e, ctx):
    i = e.sweep
    if len(bars) <= i + 13:
        return None
    return dict(
        date=day,
        minute=i,
        level=e.level,
        side=e.side,
        volatility=ctx.volatility,
        approach=float(10000 * e.side * (bars[i, O] / bars[max(0, i - 5), O] - 1)),
        penetration=abs(e.extreme / e.price - 1) * 10000,
        reclaim=e.reclaim,
        push=e.push is not None,
        high_volume=e.high_volume,
        volume_rank=e.rank,
        retest=e.retest is not None,
        return_bps=float(10000 * e.side * (bars[i + 13, O] / bars[i + 10, O] - 1)),
    )


def examples(trades, days):
    """Retain a small candle window for visual review, keeping all stage indices relative."""
    result = []
    for t in trades:
        bars = days[t["date"]]
        a = max(0, t["sweep"] - 10)
        b = min(len(bars), t["exit_minute"] + 6)
        candles = [[clock(i), *bars[i, :V].tolist(), int(bars[i, V])] for i in range(a, b)]
        result.append(
            t
            | dict(
                candles=candles,
                sweep=t["sweep"] - a,
                push=t["push"] - a,
                retest=t["retest"] - a,
                fill=t["enter_minute"] - a,
                close=t["exit_minute"] - a,
            )
        )
    return result


def evaluate_period(days, start, end):
    """Evaluate families independently. Never let another strategy affect primary fills."""
    if list(days) != sorted(days):
        raise ValueError("Expected ascending daily history")
    history = []
    calendar = {}
    ledgers = {
        key: []
        for key in (
            "prior",
            "opening",
            "block",
            "breach",
            "reclaim",
            "push",
            "volume",
            "retest",
            "delay",
            "stress",
        )
    }
    missing = Counter()
    counts = Counter()
    rows, events = [], []
    sessions_no_history = 0
    for day, bars in days.items():
        if day > end:
            break
        if day < start:
            history.append(bars)
            continue
        calendar[day] = 0.0
        ctx = context(history)
        if not ctx:
            sessions_no_history += 1
            history.append(bars)
            continue
        previous_wick = stale_wick(history[-1])
        history.append(bars)
        for level in ("prior", "opening", "block"):
            if level == "block" and day < START:
                continue
            group = attempts(bars, ctx, level)
            if level == "prior":
                events.extend(dict(date=day, **vars(e)) for e in group)
            group = [e for e in group if e.state != "dual_breach"]
            if level == "prior":
                for e in group:
                    counts["breach"] += 1
                    counts["reclaim"] += int(e.reclaim)
                    counts["push"] += int(e.push is not None)
                    counts["volume"] += int(e.high_volume)
                    counts["retest"] += int(e.signal() is not None)
            if level != "block":
                for e in group:
                    record = event_record(day, bars, e, ctx)
                    if record is not None:
                        rows.append(record)
            variants = [level]
            if level == "prior" and day >= START:
                variants += ["breach", "reclaim", "push", "volume", "retest", "delay", "stress"]
            for variant in variants:
                rule = (
                    variant
                    if variant in {"breach", "reclaim", "push", "volume", "retest"}
                    else "full"
                )
                for e, i, j in decisions(group, rule, delay=2 if variant == "delay" else 1):
                    if j >= len(bars):
                        missing[variant] += 1
                        continue
                    tr = execute(
                        day,
                        bars,
                        e,
                        i,
                        j,
                        previous_wick if level == "prior" else False,
                        0.02 if variant == "stress" else 0.01,
                        signal=e.signal(rule),
                    )
                    ledgers[variant].append(tr)
                    if variant == "prior":
                        calendar[day] = money(calendar[day] + tr["net"])
    return dict(
        daily=calendar,
        ledgers=ledgers,
        missing=dict(missing),
        counts=dict(counts),
        no_history=sessions_no_history,
        rows=rows,
        events=events,
    )


def drift_adjusted(days, daily, trades):
    months = defaultdict(list)
    for d in daily:
        months[d[:7]].append(d)
    paired = daily.copy()
    unresolved = 0
    for t in trades:
        day = t["date"]
        i, j = t["enter_minute"], t["exit_minute"]
        drifts = [
            float(t["side"] * (days[d][j, O] - days[d][i, O]) * SIZE)
            for d in months[day[:7]]
            if d != day and len(days[d]) > j
        ]
        if not drifts:
            unresolved += 1
            continue
        t["drift"] = fsum(drifts) / len(drifts)
        paired[day] -= t["drift"]
    return paired, unresolved


def comparison(name, trades, description, unit="100 SPY"):
    net = money(fsum(t["net"] for t in trades))
    return dict(
        name=name,
        n=len(trades),
        gross=money(fsum(t["gross"] for t in trades)),
        net=net,
        unit=unit,
        description=description,
    )


def comparisons(test):
    ledger = test["ledgers"]
    rows = [
        ("prior", "Full setup", "Previous full session high and low. The sole decision rule."),
        ("stress", "Extra cent per fill", "Double the assumed spread and slippage on both fills."),
        ("delay", "Extra minute of delay", "Same holding time after a two-minute wait."),
        ("breach", "First breach", "Fade the first breach without requiring a reclaim."),
        ("reclaim", "Reclaim only", "Sweep candle closed back inside the level."),
        (
            "push",
            "Push only",
            "Require a directional close through the sweep candle's opposite extreme.",
        ),
        ("volume", "Push with volume", "Top-quartile push without waiting for a retest."),
        (
            "retest",
            "Any-volume retest",
            "Push and successful retest without a minimum volume rank.",
        ),
        (
            "opening",
            "Opening range",
            "Use extremes of the first 30 minutes as a separate benchmark.",
        ),
        (
            "block",
            "More frequent levels",
            "Refresh each level pair from the last completed half hour.",
        ),
    ]
    result = [comparison(label, ledger[key], detail) for key, label, detail in rows]
    result.append(
        comparison(
            "Wick check",
            [t for t in ledger["prior"] if not t["wick_warning"]],
            "Exclude days with unusual price extremes known by confirmation.",
        )
    )
    return result
