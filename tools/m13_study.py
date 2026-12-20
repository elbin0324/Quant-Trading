"""Build prior-year forecasts and audit participation separately from net economics."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pandas as pd

from quant import m13_account as a
from quant import m13_learn
from quant.m2_sim import sessions
from quant.m4_account import fills
from quant.m5_panel import dump, write_table
from quant.m6c_verify import CALENDAR
from tools.m13_build import STORE, YEARS, dates, load

OUT = Path("artifacts/model13")
CAL = [
    *a.ID,
    "mark",
    "pts",
    "edge_r",
    "best_side",
    "p_follow",
    "mag_r",
    "raw_common_r",
    "common_r",
    "p_long",
    "p_short",
    "score",
    *(f"n_{s}_{k}" for s in ("long", "short") for k in ("exit_s", "reason", "net")),
]


def csv(rows, name):
    rows.to_csv(
        OUT / (name + ".csv.gz"),
        index=False,
        compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
    )


def manifest():
    dump(
        OUT / "sha256.json",
        {
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in sorted(OUT.iterdir())
            if p.is_file() and p.name != "sha256.json" and not p.name.startswith(".")
        },
    )


def annual(panel, extra, year):
    start = f"{year - 1}-10-01"
    until = str(year + 1)
    train = panel.loc[panel.date < start]
    prior = panel.loc[(panel.date >= start) & (panel.date < str(year))]
    current = panel[panel.date.str.startswith(str(year))]
    second = extra[extra.date.str.startswith(str(year))]
    test = pd.concat([prior, current, second], ignore_index=True)
    pred, audit = m13_learn.fit_predict(train, test, year=year)
    audit["extra_scored"] = len(second)
    if not pred.index.equals(test.index):
        raise ValueError("Scoring alignment error")
    scored = pd.concat([test, pred], axis=1, verify_integrity=True)
    now = len(prior)
    n = now + len(current)
    q4 = a.ordered(scored.iloc[:now])
    days = [d for d in sessions() if start <= d < until]
    cal_days = [d for d in days if d < str(year)]
    selection = a.calibrate(q4, cal_days)
    cutoffs = a.thresholds(scored.iloc[:n], days, selection["k"])
    primary = a.gate(scored.iloc[now:n], cutoffs)
    secondary = a.gate(scored.iloc[n:], cutoffs)
    return primary, secondary, q4[CAL].assign(year=year), audit, selection


def fit():
    panel, extras = load(YEARS), load(["seconds"])
    main, extra, cal, fits, choices = [], [], [], {}, {}
    for year in YEARS[1:]:
        rows, secondary, calibration, audit, selection = annual(panel, extras, int(year))
        main.append(rows)
        if len(secondary):
            extra.append(secondary)
        cal.append(calibration)
        fits[year] = audit
        choices[year] = selection
        print(year, selection, flush=True)
    for name, frames in [("main", main), ("extra", extra)]:
        joined = pd.concat(frames, ignore_index=True)
        if joined.duplicated(a.ID).any():
            raise ValueError("Overlapping test blocks")
        write_table(STORE / (name + ".parquet"), joined)
    dump(OUT / "fits.json", fits)
    dump(STORE / "calibration.json", choices)
    csv(pd.concat(cal, ignore_index=True), "calibration")


def account_data(offers, days, *, engine=a):
    ledgers = []
    accounts = {}
    routing = {}
    traces = []
    for policy in engine.POLICIES:
        accounts[policy] = {}
        routing[policy] = {}
        for scenario in engine.SCENARIOS:
            log = []
            rows = engine.route(offers, policy, scenario, log=log)
            stats = engine.summarize(rows, days)
            accounts[policy][scenario] = stats
            routing[policy][scenario] = dict(Counter(p["status"] for p in log))
            if len(rows):
                ledgers.append(rows)
            frame = pd.DataFrame(log, columns=["date", "trigger", "status"])
            trace = pd.DataFrame(index=pd.Index(days, name="date"))
            if len(frame):
                by_day = frame.groupby(["date", "status"]).size().unstack(fill_value=0)
                trace = trace.join(by_day)
            for col in ["occupied", "floor", "loss_budget", "halt", "sent"]:
                if col not in trace:
                    trace[col] = 0
                trace[col] = trace[col].fillna(0).astype(int)
            closed = fills(rows)
            trace["fills"] = closed.groupby("date").size().reindex(days, fill_value=0)
            trace["net"] = closed.groupby("date").net.sum().reindex(days, fill_value=0.0).round(2)
            trace["equity"] = (30000 + trace.net.cumsum()).round(2)
            traces.append(trace.reset_index().assign(policy=policy, scenario=scenario))
            if stats["n"] != int(trace.fills.sum()) or stats["ending"] != trace.equity.iloc[-1]:
                raise ArithmeticError("Inconsistent trade history")
            print(
                policy,
                scenario,
                stats["n"],
                stats["net"],
                stats["activity"]["hist"],
                stats["recent"]["activity"]["hist"],
                flush=True,
            )
    return (
        pd.concat(ledgers, ignore_index=True),
        pd.concat(traces, ignore_index=True),
        accounts,
        routing,
    )


def study(main):
    counts = {
        y: json.loads((STORE / (y + ".json")).read_text())["counts"] for y in YEARS + ["seconds"]
    }
    coverage = {
        d: details
        for y in YEARS[1:]
        for d, details in json.loads((STORE / (y + ".json")).read_text())["days"].items()
    }
    if list(coverage) != CALENDAR or sum(x.get("eligible", 0) for x in coverage.values()) != len(
        main
    ):
        raise ValueError("Calendar or event mismatch")
    ledger, daily, accounts, routing = account_data(main, CALENDAR)
    counts_by_day = pd.DataFrame(
        [
            dict(
                date=day,
                eligible=r.get("eligible", 0),
                coverage=("roll" if r.get("roll") else "missing" if r.get("missing") else "tape"),
            )
            for day, r in coverage.items()
        ]
    )
    csv(daily.merge(counts_by_day, on="date", validate="m:1"), "daily")
    csv(ledger, "ledger")
    dump(
        OUT / "summary.json",
        dict(
            days=CALENDAR,
            coverage=counts,
            accounts=accounts,
            routing=routing,
            calibration=json.loads((STORE / "calibration.json").read_text()),
            verdict=a.verdict(accounts["model"]),
        ),
    )
    public = [
        col
        for col in main
        if not col.startswith(("g_", "x_", "e_", "placebo_"))
        or col
        in {
            "x_clock_cash",
            "x_level_count",
            "x_volume_ok",
            "x_volume_surge",
            "g_speed_change",
            "g_eff_change",
            "e_sweep",
            "x_history_tests",
        }
    ]
    csv(main[public], "offers")
    return ledger


def run(parts):
    OUT.mkdir(parents=True, exist_ok=True)
    if "fit" in parts:
        fit()
    main = a.ordered(load(["main"]))
    if "accounts" in parts:
        ledger = study(main)
    else:
        ledger = pd.read_csv(OUT / "ledger.csv.gz", float_precision="round_trip")
    if "challenge" in parts:
        from tools.m13_challenge import challenge

        dump(OUT / "challenge.json", challenge(main, ledger, CALENDAR))
    if "seconds" in parts:
        from tools.m13_seconds import study as check

        dump(OUT / "seconds.json", check(a.ordered(load(["extra"])), main, dates(True)))
    if "components" in parts:
        from tools.m13_components import components

        dump(
            OUT / "components.json",
            components(main, json.loads((OUT / "fits.json").read_text()), CALENDAR),
        )
    if "exits" in parts:
        from tools.m13_exits import study as compare

        dump(OUT / "exits.json", compare(main, ledger, CALENDAR))
    manifest()


if __name__ == "__main__":
    choices = ["fit", "accounts", "challenge", "seconds", "components", "exits"]
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--parts", choices=choices, nargs="+", default=choices)
    run(cli.parse_args().parts)
