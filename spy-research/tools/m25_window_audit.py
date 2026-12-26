"""Independently check the archived V23–25 rolling accounts from tick traces and proposals.

The check uses the published decisions, paths and observations. It requires every
committed leg to be priced. It reads no original ledger totals or private market files.
"""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

KEY = ["date", "s"]
LAG = {6: 372, 12: 622}
STARTS = [f"{2021 + i // 12}-{1 + i % 12:02d}" for i in range(61)]


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _table(home, key):
    x = pd.read_csv(home / (key + ".csv.gz"), float_precision="round_trip")
    return x[x.date.ge("2021")]


def _traces(home):
    with gzip.open(home / "traces.json.gz", "rt", encoding="ascii") as source:
        for line in source:
            day, second, t, p = json.loads(line)
            if day >= "2021":
                yield (day, second), np.asarray(t) + second, np.asarray(p)


def _sales(path, review):
    """Only V24 can replace the trail or an uncommitted early instruction."""

    def leg(a, prefix):
        return tuple(getattr(a, prefix + "_" + k) for k in ("exit_s", "exit", "gap"))

    sales = {arm: leg(path, arm) for arm in ("static", "trail", "early")}
    if review is not None and review.flatten:
        _require(review.eligible and review.predicted_gain <= 0, "Unsupported review sale")
        sales["trail"] = leg(review, "flat")
        if pd.isna(path.early_trigger_s) or path.early_trigger_s > review.review_s:
            sales["early"] = sales["trail"]
    return sales


def _mark(t, p, path, sales, arm, qty, split):
    """Replay the value of each contract independently up to its observed exit."""
    legs = [sales[arm]] * (qty - int(split)) + [sales["early"]] * int(split)
    if pd.isna(path.entry_s) or any(pd.isna(z[0]) for z in legs):
        return None
    i = int(t.searchsorted(path.entry_s))
    _require(i < len(t) and t[i] == path.entry_s and p[i] == path.entry, "Missing entry mark")
    end = max(int(sec) for sec, _, _ in legs)
    j = int(t.searchsorted(end))
    ticks = p[i : j + 1] - p[i]
    value = np.zeros(len(ticks), dtype=np.int64)
    for sec, mark, _ in legs:
        k = int(t.searchsorted(sec))
        _require(i <= k < len(t) and t[k] == sec and p[k] == mark, "Missing exit mark")
        value += ticks[np.minimum(np.arange(len(ticks)), k - i)]
    value = value * (125 * int(path.side)) - LAG[path.delay] * qty
    high = np.maximum.accumulate(np.r_[0, value])
    gap = bool(path.entry_gap or any(z[2] for z in legs))
    return end, gap, int(value[-1]), int(value.min()), int(high[-1]), int((high[1:] - value).max())


def _opportunities(home, version, days):
    """Price every possible quantity before evaluating any account."""
    e = _table(home, "events")
    x = e.merge(_table(home, "scores")[KEY + ["full_side"]], on=KEY, validate="1:1").sort_values(
        KEY
    )
    sign = x.rule if version == 23 else x.d
    _require(
        len(x) == len(e) and x.full_side.eq(sign).all() and x.date.isin(days).all(),
        "Wrong entry signs",
    )
    paths = _table(home, "timed" if version == 25 else "paths")
    lookup = {(p.date, p.s, p.delay, p.side): p for p in paths.itertuples()}
    _require(len(lookup) == len(paths) == 4 * len(e), "Missing path pair")
    reviews = {}
    if version == 24:
        keys = [*KEY, "delay", "eligible"]
        choices = _table(home, "reviews").merge(_table(home, "actions"), on=keys, validate="1:1")
        _require(
            len(choices) == 2 * len(e) and choices.predicted_gain.le(0).eq(choices.flatten).all(),
            "Wrong review action",
        )
        reviews = {(r.date, r.s, r.delay): r for r in choices.itertuples()}
    decisions = defaultdict(list)
    for event, (key, t, dp) in zip(x.itertuples(), _traces(home), strict=True):
        _require(
            key == (event.date, event.s)
            and len(t) == len(dp)
            and (np.diff(t) > 0).all()
            and dp[t == event.s].tolist() == [0],
            "Trace chronology",
        )
        if not event.full_side:
            continue
        for lag in LAG:
            path = lookup[(*key, lag, event.full_side)]
            review = reviews[(*key, lag)] if version == 24 else None
            sales = _sales(path, review)
            quotes = {}
            for qty in (1, 2, 3):
                for arm, split in (
                    ("static" if version == 25 else "trail", False),
                    ("trail", qty >= 2),
                ):
                    quotes[qty, arm, split] = _mark(
                        t, dp + event.mark, path, sales, arm, qty, split
                    )
            decisions[event.date, lag].append((event.s, 125 * event.r + LAG[lag], quotes))
    return decisions


def _account(days, offers, lag, name):
    """Start with USD 10,000 spendable above the floor. Retain every intervening date."""
    risk = 24000 if name.endswith("240") else 12000
    limit = 1 if name in ("full_static", "full_dynamic") else 3
    arm = "static" if name.startswith(("full_fixed", "full_static")) else "trail"
    net = peak = drawdown = positions = contracts = blocks = 0
    for day in days:
        free = 0
        opening = net
        for s, unit, prices in offers.get((day, lag), []):
            if s < free:
                continue
            if 1_000_000 + net < unit:
                blocks += 1
                continue
            q = min(limit, risk // unit, (1_000_000 + net) // unit, (30000 + net - opening) // unit)
            if q < 1:
                continue
            x = prices[q, arm, q >= 2 and name == "full_split240"]
            _require(x is not None, "Unpriced order in rolling account")
            free, gap, delta, low, high, within = x
            drawdown = max(drawdown, within, peak - net - low)
            peak = max(peak, net + high)
            net += delta
            positions += 1
            contracts += q
            if gap:
                break
    return dict(
        start=days[0][:7],
        end=days[-1],
        days=len(days),
        partial=days[-1] == "2026-12-11",
        n=positions,
        contracts=contracts,
        net_cents=net,
        gross_cents=net + contracts * LAG[lag],
        marked_drawdown_cents=drawdown,
        floor_blocks=blocks,
        available=True,
    )


def _summary(rows):
    valid = [x for x in rows if not x["partial"]]
    net = [x["net_cents"] for x in valid]
    drawdown = [x["marked_drawdown_cents"] for x in valid]
    return dict(
        complete=len(valid),
        available=len(valid),
        positive=sum(n > 0 for n in net),
        median_net_cents=median(net),
        min_net_cents=min(net),
        max_net_cents=max(net),
        median_marked_drawdown_cents=median(drawdown),
        max_marked_drawdown_cents=max(drawdown),
        with_floor_blocks=sum(x["floor_blocks"] > 0 for x in valid),
    )


def _compare(expected, actual, where):
    for name, value in expected.items():
        if actual.get(name) != value:
            raise ValueError(f"{where} {name} expected {value} observed {actual.get(name)}")


def verify(version, root=Path("artifacts")):
    home = root / f"model{version}"
    report = json.loads((root / "model25" / f"windows{version}.json").read_text())
    days = [
        x["date"]
        for x in json.loads((home / "coverage.json").read_text())
        if x["period"] == "evaluation"
    ]
    _require(
        days == sorted(set(days)) and len(days) == 1482 and days[-1] == "2026-12-11",
        "Wrong calendar",
    )
    primary = "full_static" if version == 25 else "full_dynamic"
    route = "full_fixed" if version == 25 else "full_runner"
    names = [primary, route + "120", route + "240", "full_split240"]
    _require(
        set(report["policies"]) == set(names) and report["starts"] == STARTS, "Wrong replay family"
    )
    proposals = _opportunities(home, version, days)
    periods = [
        [d for d in days if start <= d[:7] < f"{int(start[:4]) + 1}{start[4:]}"] for start in STARTS
    ]
    annual = {}
    for name in names:
        by_lag = report["policies"][name]
        _require(set(by_lag) == {"6", "12"}, "Missing latency scenario")
        for lag in LAG:
            given = by_lag[str(lag)]
            expected = [_account(span, proposals, lag, name) for span in periods]
            for row, item in zip(expected, given["windows"], strict=True):
                _compare(row, item, f"V{version} {name} {lag}s {row['start']}")
            _compare(_summary(expected), given["summary"], f"V{version} {name} {lag}s summary")
            if name == primary:
                annual[lag] = [row["net_cents"] for row in expected[::12]]
    return annual


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", choices=(23, 24, 25), type=int)
    args = cli.parse_args()
    for version in [args.model] if args.model else [23, 24, 25]:
        annual = verify(version)
        print(f"Verified V{version} across 61 starts, four policies and both delays.")
        for lag, results in annual.items():
            print(
                f"January starts 2021–26, {lag}s, last year partial, net USD",
                " ".join(f"{c / 100:,.2f}" for c in results),
            )
