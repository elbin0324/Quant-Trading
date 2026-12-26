"""Matched-clock directional scenarios. Exact account funding across randomized day blocks."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .ledger import CENT, USD, Terms, check_proposals, grid_prices, path, tape


def alternatives(data, orders, n=1000, seed=28031):
    rng = np.random.default_rng(seed)
    days, first, labels = np.unique(orders.day, return_index=True, return_inverse=True)
    dates = data["dates"][days]
    months, month = np.unique(dates // 100, return_inverse=True)
    signs = orders.side.to_numpy(np.int8)
    fs = signs[first]

    def flips(blocks):
        return rng.integers(0, 2, size=(blocks, n), dtype=np.int8) * 2 - 1

    day_flip, monthly = flips(len(days)), flips(len(months))
    shuffled = np.zeros_like(day_flip)
    for y in np.unique(dates // 10000):
        ix = dates // 10000 == y
        shuffled[ix] = fs[ix, None] * rng.permuted(np.tile(fs[ix, None], (1, n)), axis=0)
    # Long bias within each year is matched for the day's FIRST proposal only.
    np.testing.assert_array_equal((fs[:, None] * shuffled).sum(0), np.full(n, fs.sum()))
    bars = data["bars"]
    d, t = orders.day.to_numpy(), orders.t.to_numpy()
    spot = bars[d, t, 3]
    op = bars[d, 0, 0]
    amount = np.cumsum(bars[:, :, 3] * bars[:, :, 4], axis=1)
    vol = np.cumsum(bars[:, :, 4], axis=1)
    vwap = amount[d, t] / vol[d, t]
    controls = {
        "observed": signs,
        "inverse": -signs,
        "long": np.ones_like(signs),
        "short": -np.ones_like(signs),
        "from_open": np.sign(spot - op),
        "from_vwap": np.sign(spot - vwap),
    }
    matrix = np.concatenate(
        [
            np.column_stack(list(controls.values())).astype(np.int8),
            signs[:, None] * np.column_stack([day_flip, monthly[month], shuffled])[labels],
        ],
        axis=1,
    )
    group = list(controls) + ["day_flip"] * n + ["month_flip"] * n + ["shuffle_year_first"] * n
    return matrix, np.array(group)


def fees(px, q, sale):
    """Vectorized cents for SPY where a one-percent ticket cap never binds."""
    assert np.min(px) > 100 * USD
    return np.floor(
        np.maximum(100, q / 2) + q * (0.0003 + sale * (0.02 + px * 0.00206 / USD)) + 0.50000001
    ).astype("int64")


def gain(tick, q):
    return np.sign(tick) * ((np.abs(tick) * q + CENT // 2) // CENT)


def run(data, prices, orders, cfg, signs):
    """Precompute both possible settled paths at each proposal. Enforce account locks separately."""
    count = signs.shape[1]
    cash = np.full(count, cfg.cash)
    halt = np.zeros(count, bool)
    daily_halt = np.zeros(count, bool)
    pnl = np.zeros(count, dtype="int64")
    free = np.zeros_like(pnl)
    trades = np.zeros_like(pnl)
    gross = np.zeros_like(pnl)
    longs = np.zeros_like(pnl)
    last = np.zeros_like(pnl)
    previous = -1
    slip = CENT * cfg.slip
    for order in orders.itertuples():
        d, t, risk = order.day, order.t, order.risk
        if previous != d:
            previous = d
            free.fill(-1)
            pnl.fill(0)
            daily_halt.fill(False)
        eligible = np.flatnonzero((free <= t) & ~halt & ~daily_halt & (signs[order.Index] != 0))
        if not len(eligible):
            continue
        opening = prices[d, t, 3] * 1.005 + slip
        # Precompute monotone reservation and funding schedules, including q=0.
        q = np.arange(1, 1 + int(cfg.risk / (100 * risk + 1)))
        if not len(q):
            continue
        collateral = opening * q / CENT + fees(opening, q, True)
        reserve = (
            np.floor(0.50000001 + (100 * risk + 1 + 2 * cfg.slip) * q).astype("int64")
            + fees(opening + slip, q, False)
            + fees(opening - slip, q, True)
        )
        budget = np.minimum(cfg.daily + np.minimum(0, pnl[eligible]), cash[eligible] - cfg.floor)
        budget = np.minimum(cfg.risk, budget)
        qty = np.minimum(
            np.searchsorted(collateral, cash[eligible] + 1.0e-6, "right"),
            np.searchsorted(reserve, budget, "right"),
        )
        begin = t + cfg.delay
        if not data["valid"][d, : begin + 1].all():
            # The shortest proposal spacing is five minutes, longer than the delay.
            continue
        for side in (1, -1):
            take = (qty > 0) & (signs[order.Index, eligible] == side)
            if not take.any():
                continue
            ix = eligible[take]
            num = qty[take]
            entry, _, _, _, end, _, ref, marks, _ = path(
                prices[d], data["valid"][d], side, begin, risk, cfg.hold
            )
            paid = entry + side * slip
            opening_fee = fees(paid, num, side < 0)
            funded = num * paid + CENT * opening_fee <= cash[ix] * CENT
            if not funded.any():
                continue
            ix, num, opening_fee = ix[funded], num[funded], opening_fee[funded]
            fixed = opening_fee + 2 * cfg.slip * num
            earned = gain((ref - entry) * side, num)
            payout = earned - fixed - fees(ref - side * slip, num, side > 0)
            # Compute exact minimum of cent-settled liquidation values at all marks.
            # Caching by quantity avoids repeating long vectors across scenarios.
            sizes, back = np.unique(num, return_inverse=True)
            m = np.array(marks)[:, None]
            adverse = (
                gain((m - entry) * side, sizes) - fees(m - side * slip, sizes, side > 0)
            ).min(0)
            low = adverse[back] - fixed
            daily_halt[ix] |= pnl[ix] + low <= -cfg.daily
            halt[ix] |= cash[ix] + low <= cfg.floor
            cash[ix] += payout
            pnl[ix] += payout
            gross[ix] += earned
            trades[ix] += 1
            longs[ix] += int(side > 0)
            free[ix] = end
            last[ix] = data["dates"][d]
    return pd.DataFrame(
        dict(
            net=(cash - cfg.cash) / 100,
            gross=gross / 100,
            trades=trades,
            long=longs,
            floor_halt=halt,
            near_floor=cash <= cfg.floor + 202,
            last=last,
        )
    )


def study(source, folder, end=2021, n=1000):
    data = tape(source, end)
    prices = grid_prices(data)
    orders = check_proposals(data, prices, pd.read_csv(folder / "proposals.csv.gz"))
    signs, groups = alternatives(data, orders, n)
    facts = pd.read_csv(folder / "summary.csv")
    result = {
        "sign_trials": n,
        "seed": 28031,
        "proposals": len(orders),
        "proposal_dates": int(orders.day.nunique()),
        "two_sided_dates": int((orders.groupby("day").side.nunique() > 1).sum()),
    }
    for label, cfg in [("normal", Terms()), ("stress", Terms(3, 2))]:
        z = run(data, prices, orders, cfg, signs)
        observed = z.net.iloc[0]
        for name, other in [
            ("observed", "base"),
            ("inverse", "flip"),
            ("long", "all_long"),
            ("short", "all_short"),
        ]:
            a = facts[(facts.name == other) & (facts.scenario == label)]
            if len(a):
                row = z.loc[groups == name].iloc[0]
                for key, src in [
                    ("trades", "trades"),
                    ("gross", "gross"),
                    ("net", "net"),
                    ("long", "entries_long"),
                ]:
                    assert row[key] == a[src].iloc[0], (key, name, label, row[key], a[src].iloc[0])
        summary = {}
        for k in dict.fromkeys(groups):
            subset = z[groups == k]
            if len(subset) == 1:
                summary[k] = subset.to_dict("records")[0]
            else:
                summary[k] = dict(
                    net_q025_med_q975=np.round(
                        subset.net.quantile([0.025, 0.5, 0.975]), 2
                    ).tolist(),
                    gross_q025_med_q975=np.round(
                        subset.gross.quantile([0.025, 0.5, 0.975]), 2
                    ).tolist(),
                    median_count=float(subset.trades.median()),
                    positive=int((subset.net > 0).sum()),
                    equal_or_better=int((subset.net >= observed).sum()),
                    near_floor=int(subset.near_floor.sum()),
                    floor_halt=int(subset.floor_halt.sum()),
                )
        result[label] = summary
        print(label, summary, flush=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tape", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--end", type=int, default=2021)
    args = p.parse_args()
    out = study(args.tape, args.results, args.end)
    args.output.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
