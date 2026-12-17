"""Chronological scoring and whole-session accounting for Model 2."""

from __future__ import annotations

from collections import Counter, defaultdict
from math import fsum
from statistics import median

import numpy as np

from . import m2_fit
from .m2_sim import Limits

NAMES = {
    "first": "First setups",
    "linear": "Linear",
    "blend": "Nonlinear blend",
    "two": "Follow or fade",
}


def forecast(days, rows, year, variant):
    if variant == "two":
        from . import m2_twoside as dual

        known = [r for r in rows if r["date"] < str(year)]
        fit = dual.fit(known, list(days), year)
    else:
        known = [r for r in rows if r["date"] < str(year) and r["reason"] != "unresolved"]
        fit = m2_fit.fit(known, list(days), year, variant=variant)
        fit["n_omitted"] = sum(r["date"] < str(year) and r["reason"] == "unresolved" for r in rows)
    for row in rows:
        if row["date"].startswith(str(year)):
            prediction = (
                dual.score(fit, row["features"], row["follow"]["risk"])
                if variant == "two"
                else m2_fit.score(fit, row["features"], row["risk"])
            )
            row.setdefault("scores", {})[variant] = prediction
    return fit


def advice(row, variant, rank_only=False, activity=False):
    if variant == "first":
        return True, None, None
    p = row["scores"][variant]
    return p["activity" if activity else "ranked" if rank_only else "eligible"], p["net"], p["rank"]


def simulate(rows, variant, *, rank_only=False, activity=False, extra=0, delayed=False):
    limits = Limits()
    last = None
    trades = []
    for row in rows:
        key = row["date"], row["s"]
        if last and key <= last:
            raise ValueError("Candidates must be strictly chronological")
        if last is None or key[0] != last[0]:
            limits = Limits()
        last = key
        if not limits.allows(row["s"]):
            continue
        enter, net, rank = advice(row, variant, rank_only, activity)
        if not enter:
            continue
        # No outcome information was used in the filters above.
        fade = variant == "two" and row["scores"][variant]["fade"]
        if variant == "two":
            row = row["fade" if fade else "follow"]
        trade = {
            k: row[k]
            for k in (
                "date",
                "s",
                "mark",
                "kind",
                "source",
                "level",
                "stop",
                "target",
                "horizon",
                "side",
                "risk",
            )
        }
        outcome = row["delayed"] if delayed else row
        trade.update(
            {
                k: outcome[k]
                for k in ("entry_s", "entry", "exit_s", "exit", "reason", "gross", "cost", "net")
                if k in outcome
            }
        )
        trade.update(expected=net, rank=rank, fade=fade)
        if extra and trade["reason"] not in ("cancel", "unresolved"):
            trade["cost"] = round(trade["cost"] + extra, 2)
            trade["net"] = round(trade["gross"] - trade["cost"], 2)
        limits.record(trade)
        trades.append(trade)
    return trades


def closed(attempts):
    return [t for t in attempts if t["reason"] not in ("cancel", "unresolved")]


def interval(daily):
    # Sample the months as blocks, then give every scheduled day equal weight.
    months = defaultdict(list)
    for day in daily:
        months[day["date"][:7]].append(day["net"])
    m = np.array([[fsum(v), len(v)] for v in months.values()])
    draws = np.random.default_rng(27031).integers(len(m), size=(10000, len(m)))
    sums = m[draws].sum(1)
    return np.quantile(sums[:, 0] / sums[:, 1], [0.025, 0.975]).round(3).tolist()


def summarize(days, attempts, stage, period, name):
    by_day = defaultdict(list)
    trades = closed(attempts)
    for t in trades:
        by_day[t["date"]].append(t["net"])
    if not by_day.keys() <= days.keys():
        raise ValueError("Trade outside date range")
    daily = [
        dict(
            date=d,
            observed=m["observed"],
            candidates=m["candidates"],
            trades=len(by_day[d]),
            net=round(fsum(by_day[d]), 2),
        )
        for d, m in days.items()
    ]
    equity = np.cumsum([0] + [d["net"] for d in daily])
    low, high = interval(daily)
    n = len(trades)
    pnl = [t["net"] for t in trades]
    counters = Counter(t["reason"] for t in attempts)

    def total(k):
        return round(fsum(t[k] for t in trades), 2)

    result = dict(
        stage=stage,
        period=period,
        name=name,
        days=len(days),
        observed=sum(d["observed"] for d in daily),
        candidates=sum(d["candidates"] for d in daily),
        trades=n,
        per_day=round(n / len(daily), 4),
        active=sum(d["trades"] > 0 for d in daily),
        typical=median([d["trades"] for d in daily]),
        frequency=[sum(d["trades"] == i for d in daily) for i in range(4)],
        gross=total("gross"),
        cost=total("cost"),
        net=total("net"),
        win=round(sum(p > 0 for p in pnl) / n, 5) if n else 0,
        drawdown=round(float(max(np.maximum.accumulate(equity) - equity)), 2),
        low=low,
        high=high,
        cancel=counters["cancel"],
        unresolved=counters["unresolved"],
        worst=min(pnl, default=None),
        exits=dict(counters),
        predicted=round(fsum(t["expected"] or 0 for t in trades), 2)
        if name != "First setups"
        else None,
    )
    return result, daily


def compare(days, rows, first, last, stage, names):
    period = str(first) if first == last else f"{first}–{last}"
    dates = {d: m for d, m in days.items() if first <= int(d[:4]) <= last}
    panel = [e for e in rows if e["date"] in dates]
    results = []
    for name, variant, opts in names:
        ledger = simulate(panel, variant, **opts)
        agg, daily = summarize(dates, ledger, stage, period, name)
        results.append((agg, daily, ledger))
    return results


def print_rows(results):
    for r, _, _ in results:
        print(
            f"{r['period']:<10} {r['name']:<25} {r['trades']:5d} fills, {r['active']:3d} days, "
            f"{r['gross']:+10.2f} gross, {r['net']:+10.2f} net, "
            f"[{r['low']:+6.2f}, {r['high']:+6.2f}] per day, {r['unresolved']} unresolved",
            flush=True,
        )
