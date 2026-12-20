"""Run the predeclared lagged volatility comparison from V14 release files."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m14_account as a
from quant import m14_options as opt
from quant.m2_sim import sessions
from quant.m4_account import daily_pnl, fills, interval
from quant.m5_panel import dump
from tools.m14_study import CALENDAR, OUT, csv, read

BASE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/"


def build(path):
    import exchange_calendars as xc

    series, source = {}, {}
    for name in opt.INDICES:
        p = path / (name + "_History.csv")
        field = name if name in ("VVIX", "SKEW") else "CLOSE"
        data = pd.read_csv(p)
        data.index = pd.to_datetime(data.DATE, format="%m/%d/%Y")
        if not data.index.is_unique or not data.index.is_monotonic_increasing:
            raise ValueError("Ambiguous input series")
        series[name] = data[field]
        source[name] = dict(
            url=BASE + p.name,
            sha256=sha256(p.read_bytes()).hexdigest(),
            field=field,
            rows=len(data),
        )
    dates = sessions()
    exchange = xc.get_calendar("XNYS").sessions_in_range("2019-12-01", dates[-1])
    result = opt.calendar(dates, exchange, pd.DataFrame(series))
    csv(result, "lagged")
    dump(OUT / "cboe.json", source)


def run():
    lagged = read("lagged")
    events, seed = read("offers"), read("seed")
    extended, fits = opt.extended(seed, events, lagged)
    _, side, delta = a.decision(extended, events.pts)
    q = events.assign(signed_r=extended, edge_r=abs(extended), v14_side=side)
    rows = q[a.ID].assign(options_r=extended, side=side, net_est=abs(delta) - a.BASE)
    csv(rows, "options")
    orders = read("ledger")
    orders = orders[orders.policy == "model"]
    books = []
    accounts = {}
    difference = {}
    for scenario in a.SCENARIOS:
        b = a.route(q, "model", scenario)
        books.append(b.assign(policy="options"))
        accounts[scenario] = a.summarize(b, CALENDAR)
        ref = orders[orders.scenario == scenario]
        net = daily_pnl(b, CALENDAR) - daily_pnl(ref, CALENDAR)
        shared = fills(b).merge(fills(ref), on=a.ID, validate="1:1")
        difference[scenario] = dict(
            shared=len(shared),
            opposite=int(shared.side_x.ne(shared.side_y).sum()),
            net=round(float(net.sum()), 2),
            mean=float(net.mean()),
            ci=interval(net, CALENDAR),
        )
    csv(pd.concat(books, ignore_index=True), "options-ledger")
    report = dict(
        fits=fits,
        accounts=accounts,
        difference=difference,
        verdict=a.verdict(accounts),
        observations=len(lagged),
        complete=int(lagged.available.eq(6).sum()),
        one_day=int(lagged.has_one.sum()),
        approved=int(np.count_nonzero(side)),
        changed=int(events.v14_side.ne(side).sum()),
    )
    dump(OUT / "options.json", report)
    for s, x in accounts.items():
        print(s, x["n"], x["net"], x["unresolved"], difference[s])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", type=Path, help="Path to six official Cboe CSVs")
    args = parser.parse_args()
    if args.rebuild:
        build(args.rebuild)
    run()
