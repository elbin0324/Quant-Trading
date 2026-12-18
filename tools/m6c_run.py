"""Historical cadence experiment. The calendar is used only to measure outcomes."""

import argparse
import gzip
import json
from collections import Counter

import duckdb
import numpy as np
import pandas as pd

from quant.m2_sim import sessions
from quant.m4_account import daily_pnl, fills, interval, stats
from quant.m4_freeze import digest
from quant.m4_replay import DATA
from quant.m5_panel import dump
from quant.m5_quality import roll_window
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_exit import PLANS
from quant.m6_study import check, get
from quant.m6c_engine import boundaries, thresholds, trades
from tools.m6_joint_run import INDEX, execution
from tools.m6c_fit import OUT, STORE, YEARS

SEEDS = 32


def export(table, name):
    content = table.to_csv(index=False).encode()
    (OUT / name).write_bytes(gzip.compress(content, mtime=0))


def seal():
    files = {
        str(p.relative_to(OUT)): digest(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p.name != "sha256.json" and p.suffix in (".json", ".html", ".gz")
    }
    dump(OUT / "sha256.json", files)


def schedule(day, n):
    status = "eligible" if n else "no_signal"
    if roll_window(day):
        status = "roll"
    elif not (DATA / "m2" / (day + ".npy")).exists():
        status = "missing"
    if (status == "eligible") != bool(n):
        raise ValueError("Unexpected trade on unavailable date")
    return dict(date=day, status=status, offers=int(n))


def inputs(year):
    path = STORE / f"{year}.parquet"
    model = get(OUT / "fits" / f"{year}.json")
    if (
        digest(path) != model["scores_sha256"]
        or not model["latest"] < model["cutoff"] == f"{year - 1}-10-01"
    ):
        raise ValueError("Unverified fit")
    with duckdb.connect(config={"threads": 1}) as db:
        q = db.read_parquet(str(path)).order("date,trigger,s,plan").df()
    if q.date.min() < model["cutoff"] or q.date.max() >= str(year + 1):
        raise ValueError("Calibration boundary")
    q["threshold"] = thresholds(q, q.score.to_numpy())
    q["window"] = boundaries(q.trigger.to_numpy())
    current = q.loc[q.date >= str(year)].reset_index(drop=True)
    # Bring in execution outcomes only after scores and cutoffs have been set.
    a = execution(year).drop(columns=["prior", "score"])
    a = current.merge(a, on=INDEX, how="left", validate="one_to_one")
    if len(a) != len(current) or a.reason.isna().any() or not a[INDEX].equals(current[INDEX]):
        raise ValueError("Missing execution row")
    return q, a


def details(ledger, days):
    report = stats(ledger, days)
    done = fills(ledger)
    v = done.groupby("date").size().reindex(days, fill_value=0).to_numpy(int)
    if (v > 3).any():
        raise ValueError("Daily limit")
    counts = np.bincount(v, minlength=4)
    w = np.convolve((v > 0).astype(int), np.ones(60, dtype=int), mode="valid")
    report.update(
        counts=counts.tolist(),
        coverage=float((v > 0).mean()),
        worst60=int(w.min()),
        plans=done.plan.value_counts().to_dict(),
        windows=np.bincount(done.window.to_numpy(int), minlength=3).tolist(),
        annual={},
    )
    for y in sorted({d[:4] for d in days}):
        keep = np.array([d.startswith(y) for d in days])
        c = np.bincount(v[keep], minlength=4)
        r = done[done.date.str.startswith(y)]
        report["annual"][y] = dict(
            counts=c.tolist(),
            scheduled=int(keep.sum()),
            trades=len(r),
            coverage=float((v[keep] > 0).mean()),
            frequency=float(v[keep].mean()),
            net=round(float(r.net.sum()), 2),
        )
    return report


def ledger_period(years):
    return [d for d in sessions() if int(d[:4]) in years]


def payload(report, ledgers):
    runs = {}
    for k in SCENARIOS:
        b = fills(ledgers.loc[ledgers.scenario == k])
        runs[k] = json.loads(b.to_json(orient="records", double_precision=15))
    dump(STORE / "dashboard.json", dict(days=report["days"], runs=runs))


def replay():
    frames = [inputs(y) for y in YEARS]
    source = pd.concat([t for _, t in frames], ignore_index=True)
    cal = pd.concat(
        [q[q.date < str(y)].assign(year=y) for y, (q, _) in zip(YEARS, frames, strict=True)]
    )
    export(cal[["year", *INDEX, "window", "score"]], "calibration.csv.gz")
    export(source[[*INDEX, "pts", "window", "score", "threshold"]], "offers.csv.gz")
    counts = Counter(source.date)
    if not set(counts).issubset(set(sessions())):
        raise ValueError("Out-of-scope date")
    days = [schedule(d, counts[d]) for d in sessions() if d >= "2021"]
    report = dict(days=days, stages={}, cost_floor={})
    ledgers = []
    for name, years in STAGES.items():
        a = source[source.date.str[:4].astype(int).isin(years)].reset_index(drop=True)
        score, limit = a.score.to_numpy(), a.threshold.to_numpy()
        dates = ledger_period(years)
        stage = report["stages"][name] = {}
        for scenario in SCENARIOS:
            rows = trades(a, scenario, score, limit)
            ledgers.append(rows)
            r = stage[scenario] = details(rows, dates)
            print(
                name,
                scenario,
                r["counts"],
                r["n"],
                round(r["frequency"], 3),
                r["net"],
                r["unresolved"],
                flush=True,
            )
        covered = trades(
            a, "normal", score, np.maximum(limit, 3.72 / (5 * a.pts.to_numpy())), "cost_floor"
        )
        report["cost_floor"][name] = details(covered, dates)
    ledger = pd.concat(ledgers, ignore_index=True)
    export(ledger, "ledger.csv.gz")
    no_unresolved = all(
        r["unresolved"] == 0 for period in report["stages"].values() for r in period.values()
    )
    annual = [
        v for period in report["stages"].values() for v in period["normal"]["annual"].values()
    ]
    report["frequency_pass"] = bool(
        no_unresolved and all(1 <= v["frequency"] <= 3 and v["coverage"] >= 0.8 for v in annual)
    )
    dump(OUT / "summary.json", report)
    payload(report, ledger)
    seal()


def noise(q, seed):
    """One reproducible uniform variate per trigger, independent of row order and outcomes."""
    day = q.date.to_numpy("datetime64[D]").astype(np.uint64)
    clock = q.trigger.to_numpy(np.uint64)
    contact = q.s.to_numpy(np.uint64)
    plan = q.plan.map(PLANS.index).to_numpy(np.uint64)
    key = (((day * 86400 + clock) * 86400 + contact) * 6 + plan) * SEEDS + seed
    z = key + np.uint64(0x9E3779B97F4A7C15)
    z = (z ^ (z >> 30)) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> 27)) * np.uint64(0x94D049BB133111EB)
    return ((z ^ (z >> 31)) >> 11).astype(float) / 2**53


def comparison():
    report = get(OUT / "summary.json")
    regular = pd.read_csv(OUT / "ledger.csv.gz")
    controls = {}
    for name, years in STAGES.items():
        frames = [inputs(y) for y in years]
        a = pd.concat([t for _, t in frames], ignore_index=True)
        days = ledger_period(years)
        diff = daily_pnl(regular[(regular.scenario == "normal") & regular.date.isin(days)], days)
        paths = []
        counts = []
        for seed in range(SEEDS):
            candidates = []
            for y, (q, _) in zip(years, frames, strict=True):
                score = noise(q, seed)
                limits = thresholds(q, score)
                candidates.append(np.column_stack([score, limits])[q.date.to_numpy() >= str(y)])
            score, limits = np.vstack(candidates).T
            r = trades(a, "normal", score, limits, "control")
            paths.append(daily_pnl(r, days))
            counts.append(len(fills(r)))
        avg = np.mean(paths, axis=0)
        gain = diff - avg
        ci = interval(gain, days)
        controls[name] = dict(
            mean_net=float(avg.sum()),
            n=SEEDS,
            mean_trades=float(np.mean(counts)),
            paired_change=float(gain.sum()),
            daily_ci=ci,
            runs=[
                dict(net=round(float(p.sum()), 2), trades=n)
                for p, n in zip(paths, counts, strict=True)
            ],
        )
        print(name, controls[name]["mean_net"], controls[name]["mean_trades"], ci, flush=True)
    stage = report["stages"]
    recent = stage["final"]["normal"]
    gates = dict(
        positive_stages=all(v["normal"]["net"] > 0 for v in stage.values()),
        both_years=all(v["net"] > 0 for v in recent["annual"].values()),
        stress=all(v["net"] > 0 for v in stage["final"].values()),
        drawdown=recent["drawdown"] < 3000,
        resolved=all(r["unresolved"] == 0 for tbl in stage.values() for r in tbl.values()),
        net_bound=recent["ci"][0] > 0,
        control_bound=controls["final"]["daily_ci"][0] > 0,
    )
    dump(
        OUT / "comparison.json",
        dict(controls=controls, economic_checks=gates, economic_pass=all(gates.values())),
    )
    seal()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=["replay", "comparison"])
    args = cli.parse_args()
    check()
    if args.step == "replay":
        replay()
    else:
        comparison()
