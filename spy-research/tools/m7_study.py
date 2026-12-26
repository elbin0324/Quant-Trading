"""Lock the development decision and run a sequential, cost-aware historical replay."""

import argparse
import gzip
from pathlib import Path

import duckdb
import pandas as pd

from quant.m2_sim import sessions
from quant.m4_account import daily_pnl, fills, interval
from quant.m4_freeze import digest
from quant.m5_panel import dump
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_study import get
from quant.m7_account import account, assemble, choose, qualifies, summary
from quant.m7_learn import NAMES
from tools.m6c_run import schedule
from tools.m7_panel import OUT, ROOT, load

LOCK = Path("docs/m7-selection.json")
CORE = (
    "quant/m7_account.py quant/m7_learn.py quant/m7_exit.py quant/m7_state.py quant/m7_ml.py "
    "tools/m7_panel.py tools/m7_context.py tools/m7_study.py tools/m7_train.py docs/m7-plan.md "
    "quant/m6c_engine.py quant/m6_account.py quant/m6_levels.py quant/m6_exit.py quant/m6_panel.py "
    "quant/m6_train.py quant/m4_account.py quant/m5_quality.py quant/m3_replay.py quant/m2_sim.py "
    "tools/m6_offers.py tools/m6c_run.py tools/m6_joint_run.py"
).split()
TABLES = ("ledger", "offers", "calibration", "controls")


def fingerprint():
    refs = [Path(p) for p in CORE] + [ROOT / "2020.parquet", ROOT / "development.json"]
    refs += [ROOT / f"development-{name}.csv.gz" for name in TABLES]
    for year in STAGES["development"]:
        refs += [ROOT / f"{year}{s}.parquet" for s in ("", "-cal", "-pred")]
        refs.append(OUT / "fits" / f"{year}.json")
    return {str(p): digest(p) for p in refs}


def check():
    lock = get(LOCK)
    if (
        lock["hashes"] != fingerprint()
        or lock["winner"] != get(ROOT / "development.json")["winner"]
    ):
        raise ValueError("Development inputs, model or choice changed")
    return lock["winner"]


def export(frame, stage, name):
    text = frame.to_csv(index=False).encode()
    (ROOT / f"{stage}-{name}.csv.gz").write_bytes(gzip.compress(text, compresslevel=5, mtime=0))


def data(years):
    with duckdb.connect(config={"threads": 1}) as db:

        def read(year, kind):
            return (
                db.read_parquet(str(ROOT / f"{year}-{kind}.parquet"))
                .order("date,trigger,s,plan")
                .df()
            )

        cal = pd.concat([read(y, "cal").assign(year=y) for y in years], ignore_index=True)
        pred = pd.concat([read(y, "pred") for y in years], ignore_index=True)
    for year in years:
        model = get(OUT / "fits" / f"{year}.json")
        q = cal[cal.year == year]
        if not (
            model["latest"]
            < model["cutoff"]
            == f"{year - 1}-10-01"
            <= q.date.min()
            <= q.date.max()
            < str(year)
        ):
            raise ValueError("Annual calibration overlap")
    return assemble(load(years), pred), cal


def run(stage):
    winner = None if stage == "development" else check()
    if stage == "final" and get(ROOT / "validation.json")["winner"] != winner:
        raise ValueError("Run validation on the frozen policy first")
    a, cal = data(STAGES[stage])
    dates = [d for d in sessions() if int(d[:4]) in STAGES[stage]]
    n = a.date.value_counts()
    days = [schedule(d, n.get(d, 0)) for d in dates]
    if sum(d["offers"] for d in days) != len(a):
        raise ValueError("Unknown dates")
    offers = a[
        ["date", "s", "plan", "trigger", "pts", "window", *NAMES, *[m + "_limit" for m in NAMES]]
    ]
    export(offers, stage, "offers")
    export(cal, stage, "calibration")
    ledgers = {}
    tables = {}
    for policy in NAMES:
        tables[policy] = {}
        for scenario in SCENARIOS:
            ledger = account(a, policy, scenario)
            ledgers[policy, scenario] = ledger
            tables[policy][scenario] = summary(ledger, dates)
        base = tables[policy]["normal"]
        print(
            stage,
            policy,
            "trades, coverage, net, stress",
            base["n"],
            base["coverage"],
            base["net"],
            tables[policy]["both"]["net"],
            flush=True,
        )
    winner = winner or choose(tables)
    base = ledgers[winner, "normal"]
    side = fills(base)
    matched = {
        k: round(float((side.gross * v - side.cost).sum()), 2)
        for k, v in (("opposite", -1), ("long", side.side), ("short", -side.side))
    }
    controls = {m: account(a, winner, "normal", m) for m in ("long", "short", "opposite")}
    control_ci = interval(daily_pnl(base, dates) - daily_pnl(controls["long"], dates), dates)
    export(pd.concat(ledgers.values(), ignore_index=True), stage, "ledger")
    export(pd.concat(controls.values(), ignore_index=True), stage, "controls")
    result = dict(
        winner=winner,
        days=days,
        tables=tables,
        control_ci=control_ci,
        matched=matched,
        controls={k: summary(v, dates) for k, v in controls.items()},
    )
    dump(ROOT / f"{stage}.json", result)
    if stage == "development":
        ordinary = tables[winner]["normal"]
        lock = dict(
            winner=winner,
            passing_years=sum(map(qualifies, ordinary["annual"].values())),
            hashes=fingerprint(),
        )
        if LOCK.exists() and get(LOCK) != lock:
            raise ValueError("Frozen result changed")
        dump(LOCK, lock)
        dump(OUT / "selection.json", lock)
    print(winner, tables[winner]["normal"], flush=True)


def gates(results, winner):
    picked = {k: r["tables"][winner] for k, r in results.items()}
    final = picked["final"]
    base = final["normal"]
    return dict(
        cadence=all(qualifies(y) for p in picked.values() for y in p["normal"]["annual"].values()),
        **{
            key: all(picked[key][k]["net"] > 0 for k in ("normal", "both"))
            for key in ("development", "validation")
        },
        years=all(y["net"] > 0 for y in base["annual"].values()),
        stress=all(s["net"] > 0 for s in final.values()),
        drawdown=base["drawdown"] < 3000,
        resolved=all(s["unresolved"] == 0 for p in picked.values() for s in p.values()),
        net_bound=base["ci"][0] > 0,
        control_bound=results["final"]["control_ci"][0] > 0,
    )


def collect():
    winner = check()
    results = {k: get(ROOT / f"{k}.json") for k in STAGES}
    if any(r["winner"] != winner for r in results.values()):
        raise ValueError("Changed policy")
    for table in TABLES:
        parts = [
            gzip.decompress((ROOT / f"{stage}-{table}.csv.gz").read_bytes()).split(b"\n", 1)
            for stage in STAGES
        ]
        if len({part[0] for part in parts}) != 1:
            raise ValueError("Schema mismatch")
        content = parts[0][0] + b"\n" + b"".join(p[1] for p in parts)
        (OUT / f"{table}.csv.gz").write_bytes(gzip.compress(content, compresslevel=5, mtime=0))
    report = dict(
        winner=winner,
        days=sum([v["days"] for v in results.values()], []),
        periods={k: v["tables"] for k, v in results.items()},
        controls={k: v["controls"] for k, v in results.items()},
        matched={k: v["matched"] for k, v in results.items()},
        control_ci=results["final"]["control_ci"],
        gates=gates(results, winner),
    )
    dump(OUT / "summary.json", report)
    print(report["gates"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=[*STAGES, "collect"])
    stage = parser.parse_args().stage
    if stage == "collect":
        collect()
    else:
        run(stage)
