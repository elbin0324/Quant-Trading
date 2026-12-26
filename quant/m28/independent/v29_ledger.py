"""Reconstruct V29 locked cash paths from the exported votes and proposals.

No strategy code imports or compilation. This component accepts only the exact
single-stop, single-sale and delayed opposing-vote policy in the V29 lock.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .ledger import Terms, compare, grid_prices, replay, risk_grid, tape

CASES = {
    "primary": Terms(risk=15_000, daily=30_000, hold=390),
    "below_two": Terms(
        risk=27_000,
        daily=54_000,
        hold=390,
        compound=True,
        participation=0.005,
        gross_limit=1.8,
        maintenance=0.50,
    ),
    "three": Terms(
        risk=45_000,
        daily=90_000,
        hold=390,
        compound=True,
        participation=0.005,
        gross_limit=3.0,
        maintenance=0.30,
    ),
    "three_wide": Terms(
        risk=90_000,
        daily=180_000,
        hold=390,
        compound=True,
        participation=0.005,
        gross_limit=3.0,
        maintenance=0.30,
    ),
}
CASES.update(combined=CASES["primary"], combined_three=CASES["three"])


def read_orders(folder, data, base, times, risk, ready):
    path = "combined_proposals" if base else "opportunities"
    orders = pd.read_csv(folder / (path + ".csv.gz"))
    d, t = orders.day.values, orders.t.values
    j = np.searchsorted(times, t)
    np.testing.assert_equal(times[j], t)
    assert ready[d, j].all() and (t <= 359).all() and (orders.hold == 390).all()
    assert (np.diff(390 * d + t) > 0).all()
    assert orders.side.isin([-1, 1]).all()
    np.testing.assert_allclose(orders.risk, risk[d, j], rtol=0, atol=1e-8)
    np.testing.assert_allclose(orders.spot, data["bars"][d, t, 3], rtol=0, atol=1e-8)
    return orders.assign(risk=risk[d, j])


def audit(source, results):
    data = tape(source, 2026)
    assert data["dates"][-1] == 20261218
    prices = grid_prices(data)
    times, valid, risk = risk_grid(data)
    levels = {}
    for name, start in [("recent", 2025), ("history", 2018)]:
        folder = results / name
        vote = pd.read_csv(folder / "changes.csv.gz")
        d, t, s = vote.day.values, vote.t.values, vote.side.values
        assert (np.diff(390 * d + t) > 0).all() and np.isin(s, [-1, 1]).all()
        sign = np.zeros_like(data["valid"], dtype=np.int8)
        sign[d, t] = s
        ctl = dict(exit_long=sign < 0, exit_short=sign > 0)
        o = read_orders(folder, data, False, times, risk, valid)
        joined = read_orders(folder, data, True, times, risk, valid)
        hp = joined[joined.kind == "model"].reset_index(drop=True)
        np.testing.assert_array_equal(o[["day", "t", "side"]], hp[["day", "t", "side"]])
        early = np.zeros_like(sign)
        early[:, 5:] = sign[:, :-5]
        older = np.zeros_like(sign)
        older[:, 10:] = sign[:, :-10]
        selected = (sign != 0) & ((sign == early) | (sign == older)) & (np.arange(390) <= 359)
        i, j = np.nonzero(selected & (data["dates"][:, None] >= start * 10000))
        np.testing.assert_array_equal(o[["day", "t", "side"]], np.column_stack([i, j, sign[i, j]]))
        auctions = joined[joined.kind == "auction"]
        assert (sign[auctions.day, auctions.t] * auctions.side >= 0).all()
        summary = pd.read_csv(folder / "summary.csv")
        levels[name] = {}
        for tag, cfg in CASES.items():
            for scenario, delay, slip in [("normal", 2, 1), ("stress", 3, 2)]:
                x = joined if tag.startswith("combined") else o
                book = replay(data, prices, x, replace(cfg, delay=delay, slip=slip), start, ctl)
                row = compare(book, folder / tag / scenario)
                record = summary[(summary.name == tag) & (summary.scenario == scenario)].iloc[0]
                for key in ("days", "trades", "gross", "fees", "friction", "net", "marked_dd"):
                    assert row[key] == record[key], (tag, key, row[key], record[key])
                assert row["ending"] == record.ending_equity
                tr = book["trades"]
                row.update(
                    last_funded=int(tr.date.iloc[-1]),
                    margin=int(tr.margin_hit.sum()) if cfg.maintenance else 0,
                )
                levels[name][tag + "_" + scenario] = row
                print(
                    name,
                    tag,
                    scenario,
                    row["trades"],
                    row["net"],
                    row["ending"],
                    row["marked_dd"],
                    flush=True,
                )
    return levels


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("tape", "results", "output"):
        p.add_argument(k, type=Path)
    args = p.parse_args()
    result = audit(args.tape, args.results)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
