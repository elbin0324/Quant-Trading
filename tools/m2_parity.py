"""Replay the released Model 2 portfolios on every second of 2025–26.

From a checkout with the research extra and private tape installed, run
`python -m tools.m2_parity --out parity.json`. No broker connections or refits.
"""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from quant import m2_fit, m2_twoside, m2_watch
from quant.m2_sim import sessions

MODELS = {"ranked": "two", "selected": "linear"}


@lru_cache(maxsize=4)
def model(folder, variant, year):
    module = m2_twoside if variant == "two" else m2_fit
    fit = module.load(folder / "models" / f"{variant}-{year}.json")
    if fit["variant"] != variant or fit["asof"] >= year + "-01-01":
        raise ValueError(f"Invalid {variant} fit for {year}")
    return fit


def run_day(task):
    folder, tape, strategy, day = task
    fit = model(folder, MODELS[strategy], day[:4])
    monitor = m2_watch.Monitor(day, fit, activity=strategy == "ranked")
    path = tape / (day + ".npy")
    stream = m2_watch.rows(path, None) if path.is_file() else ()
    predictions = {}

    def observe(event):
        if "forecast" in event:
            predictions[event["s"]] = event["forecast"]

    state = m2_watch.replay(monitor, stream, emit=observe)
    ledger = []
    for trade in monitor.ledger:
        prediction = predictions[trade["s"]]
        ledger.append(
            dict(
                trade,
                date=day,
                strategy=strategy,
                expected=prediction["net"],
                rank=prediction["rank"],
                fade=prediction.get("fade", False),
            )
        )
    return state, monitor.clock.samples, monitor.clock.resets, predictions, ledger


def csv_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def verify(folder, tape, workers):
    dates = sessions("2025-01-01", "2026-12-11")
    calendar = [r for r in csv_rows(folder / "calendar.csv") if r["date"] >= "2025"]
    actual = defaultdict(list)
    for row in csv_rows(folder / "ledger.csv"):
        if row["strategy"] in MODELS:
            if row["date"] not in dates:
                raise ValueError("Portfolio attempt outside the evaluation calendar")
            actual[row["strategy"], row["date"]].append(row)
    forecasts = defaultdict(dict)
    with gzip.open(folder / "signals.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["date"] >= "2025":
                forecasts[row["date"]][row["s"]] = row["scores"]

    def check(label, got, expected):
        if got != expected:
            raise ValueError(f"{label}: monitor {got!r} != batch {expected!r}")

    check("calendar", list(dates), [r["date"] for r in calendar])
    summary = dict(start=dates[0], end=dates[-1], sessions=len(dates), strategies={})
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for strategy, variant in MODELS.items():
            daily = csv_rows(folder / f"{strategy}-days.csv")
            check(strategy, list(dates), [r["date"] for r in daily])
            tasks = ((folder, tape, strategy, d) for d in dates)
            results = pool.map(run_day, tasks, chunksize=3)
            totals = Counter()
            for meta, day, result in zip(calendar, daily, results, strict=True):
                state, samples, resets, predictions, ledger = result
                date = day["date"]
                label = f"{strategy} {date}"
                check(label + " date", state["day"], date)
                check(label + " final heartbeat", state["s"], 82799)
                check(label + " samples", samples, int(meta["samples"]))
                check(label + " resets", resets, int(meta["resets"]))
                check(label + " observations", str(bool(samples)), day["observed"])
                check(label + " candidates", state["candidates"], int(day["candidates"]))
                expected = forecasts[date]
                check(label + " events", list(predictions), list(expected))
                for s, prediction in predictions.items():
                    check(f"{label} forecast {s}", prediction, expected[s][variant])
                attempts = actual[strategy, date]
                check(label + " attempts", len(ledger), len(attempts))
                for trade, reference in zip(ledger, attempts, strict=True):
                    for field, value in reference.items():
                        got = trade.get(field)
                        check(
                            f"{label} {trade['s']} {field}", "" if got is None else str(got), value
                        )
                unresolved = sum(t["reason"] == "unresolved" for t in ledger)
                check(label + " trades", state["fills"] - unresolved, int(day["trades"]))
                check(label + " net", state["realized_net"], float(day["net"]))
                check(label + " state", state["state"], "unresolved" if unresolved else "flat")
                totals.update(
                    sessions=1,
                    observed=int(bool(samples)),
                    clock_seconds=state["s"] + 1,
                    observations=samples,
                    forecasts=len(predictions),
                    active=int(bool(state["fills"])),
                    attempts=len(ledger),
                    fills=state["fills"],
                    unresolved=unresolved,
                    net_cents=round(state["realized_net"] * 100),
                )
            stats = dict(totals, variant=variant, matched=True)
            stats["net"] = stats.pop("net_cents") / 100
            summary["strategies"][strategy] = stats
            print(strategy, stats, flush=True)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, default=Path("artifacts/model2"))
    parser.add_argument("--tape", type=Path, default=Path("data/m2"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.release, args.tape, args.workers)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
