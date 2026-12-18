"""Compare predeclared, time-ordered accounts on a single opportunity set."""

import argparse
import gzip
from pathlib import Path

import duckdb
import pandas as pd

from quant.m2_sim import sessions
from quant.m4_freeze import digest
from quant.m5_panel import dump
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_study import get
from quant.m7_account import qualifies
from quant.m8_account import CONTROLS, assemble, describe, diagnostics, route
from quant.m8_learn import EXTRA, NAMES, PRIMARY
from tools.m6c_run import schedule
from tools.m8_panel import ROOT, load
from tools.m8_train import OUT

LOCK = Path("docs/m8-freeze.json")
CORE = (
    "docs/m8-plan.md quant/m8_learn.py quant/m8_account.py quant/m8_options.py "
    "tools/m8_options.py tools/m8_panel.py tools/m8_train.py tools/m8_study.py "
    "quant/m7_account.py quant/m7_exit.py quant/m7_state.py quant/m6c_engine.py "
    "quant/m6_panel.py quant/m6_exit.py quant/m6_reaction.py quant/m4_account.py "
    "quant/m4_touch.py quant/m5_quality.py quant/m3_levels.py quant/m3_engine.py "
    "tools/m6_offers.py tools/m7_context.py tools/m7_panel.py"
).split()
TABLES = ("offers", "ledger", "calibration")


def fingerprint():
    files = [Path(p) for p in CORE] + [ROOT / "development.json", ROOT / "2020.parquet"]
    files.extend(ROOT / f"development-{name}.csv.gz" for name in TABLES)
    for yr in STAGES["development"]:
        files.extend(ROOT / f"{yr}{suffix}.parquet" for suffix in ("", "-cal", "-pred"))
        files.append(OUT / "fits" / f"{yr}.json")
    return {str(p): digest(p) for p in files}


def check():
    expected = get(LOCK)
    if expected != {"primary": PRIMARY, "hashes": fingerprint()}:
        raise ValueError("Development evidence or code changed")


def data(years, kind):
    refs = [str(ROOT / f"{y}-{kind}.parquet") for y in years]
    with duckdb.connect(config={"threads": 1}) as db:
        return db.read_parquet(refs).order("date,trigger,s,plan").df()


def run(stage):
    if stage != "development":
        check()
    if stage == "final" and not (ROOT / "validation.json").is_file():
        raise ValueError("Run validation first")
    years = STAGES[stage]
    pred = data(years, "pred")
    a = assemble(load(years), pred)
    cal = data(years, "cal")
    for year in years:
        model = get(OUT / "fits" / f"{year}.json")
        used = cal[cal.year == year]
        if not (
            model["latest"]
            < model["cutoff"]
            == f"{year - 1}-10-01"
            <= used.date.min()
            <= used.date.max()
            < str(year)
        ):
            raise ValueError("Overlapping fit")
    days = [d for d in sessions() if int(d[:4]) in years]
    counts = a.date.value_counts()
    calendar = [schedule(d, counts.get(d, 0)) for d in days]
    if sum(d["offers"] for d in calendar) != len(a):
        raise ValueError("Dates outside calendar")
    runs = {}
    stats = {}
    for name in NAMES + CONTROLS:
        stats[name] = {}
        for scenario in SCENARIOS if name in NAMES else ["normal"]:
            r = route(a, name, scenario)
            runs[name, scenario] = r
            stats[name][scenario] = describe(r, days)
        b = stats[name]["normal"]
        print(
            stage,
            name,
            b["n"],
            round(b["coverage"], 3),
            b["net"],
            stats[name].get("both", {}).get("net"),
            flush=True,
        )
    report = dict(days=calendar, stats=stats, evidence=diagnostics(a, runs, days))
    dump(ROOT / f"{stage}.json", report)
    for name, frame in (
        ("offers", pred),
        ("calibration", cal),
        ("ledger", pd.concat(runs.values(), ignore_index=True)),
    ):
        path = ROOT / f"{stage}-{name}.csv.gz"
        path.write_bytes(
            gzip.compress(frame.to_csv(index=False).encode(), compresslevel=3, mtime=0)
        )
    if stage == "development":
        lock = dict(primary=PRIMARY, hashes=fingerprint())
        if LOCK.exists() and lock != get(LOCK):
            raise ValueError("Changed freeze")
        dump(LOCK, lock)
        dump(OUT / "freeze.json", lock)


def gates(reports, name):
    stats = {stage: v["stats"][name] for stage, v in reports.items()}
    final = stats["final"]
    base = final["normal"]
    primary = reports["final"]["evidence"]
    return dict(
        cadence=all(qualifies(y) for v in stats.values() for y in v["normal"]["annual"].values()),
        resolved=all(s["unresolved"] == 0 for v in stats.values() for s in v.values()),
        development=min(stats["development"][k]["net"] for k in ("normal", "both")) > 0,
        validation=min(stats["validation"][k]["net"] for k in ("normal", "both")) > 0,
        years=all(y["net"] > 0 for y in base["annual"].values()),
        stress=min(s["net"] for s in final.values()) > 0,
        drawdown=base["drawdown"] < 3000,
        net_bound=base["ci"][0] > 0,
        control_bound=primary["controls"]["long"]["ci"][0] > 0
        if name == PRIMARY
        else primary["comparisons"][name]["long_only"]["ci"][0] > 0,
    )


def additions(reports, name):
    keys = [v["evidence"]["comparisons"][name] for v in reports.values()]
    dates = {
        str(y): v["evidence"]["comparisons"][name]["annual_days"].get(str(y), 0)
        for k, v in reports.items()
        for y in STAGES[k]
    }
    own = gates(reports, name)
    return dict(
        portfolio=all(own.values()),
        coverage=min(dates.values()) >= 60,
        scores=all(
            k["matched"] and k["matched"]["direction"] < 0 and k["matched"]["payoff"] <= 0
            for k in keys
        ),
        incremental=all(k[s]["change"] > 0 for k in keys for s in ("normal", "both")),
        uncertainty=bool(keys[-1]["matched"] and keys[-1]["matched"]["direction_ci"][1] < 0),
    )


def collect():
    check()
    reports = {stage: get(ROOT / f"{stage}.json") for stage in STAGES}
    for table in TABLES:
        parts = [
            gzip.decompress((ROOT / f"{stage}-{table}.csv.gz").read_bytes()).split(b"\n", 1)
            for stage in STAGES
        ]
        if len({k[0] for k in parts}) != 1:
            raise ValueError("Inconsistent schema")
        text = parts[0][0] + b"\n" + b"".join(v[1] for v in parts)
        (OUT / f"{table}.csv.gz").write_bytes(gzip.compress(text, compresslevel=5, mtime=0))
    report = dict(
        primary=PRIMARY,
        days=sum([v["days"] for v in reports.values()], []),
        periods={k: v["stats"] for k, v in reports.items()},
        evidence={k: v["evidence"] for k, v in reports.items()},
        gates=gates(reports, PRIMARY),
        additions={k: additions(reports, k) for k in EXTRA},
    )
    dump(OUT / "summary.json", report)
    print(report["gates"])
    print(report["additions"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=(*STAGES, "collect"))
    stage = cli.parse_args().stage
    if stage == "collect":
        collect()
    else:
        run(stage)
