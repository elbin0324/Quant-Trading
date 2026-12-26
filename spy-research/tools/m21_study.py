"""Run the V21 annual study against private ES observations. No network or broker."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from time import monotonic

import pandas as pd

from quant.m2_sim import sessions
from quant.m3_replay import tape
from quant.m5_quality import roll_window

HOME = Path("artifacts/model21")
DATA = Path("data")
START = "2020-01-27"
EVAL = "2021-01-04"
END = "2026-12-11"
KEY = ["date", "s"]


def save(home, key, data):
    (home / (key + ".json")).write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")


def table(home, key, frame):
    path = home / (key + ".csv.gz")
    frame.to_csv(path, index=False, compression={"method": "gzip", "compresslevel": 4, "mtime": 0})


def read(home, key):
    return pd.read_csv(home / (key + ".csv.gz"), float_precision="round_trip", low_memory=False)


def evaluated(home, key):
    x = read(home, key)
    return x[x.date >= EVAL].reset_index(drop=True)


def load(data, day):
    return tape(data, day, False)[0]


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _visits(args):
    from quant.m21_events import events

    day, data = args
    paths = {src: data / src / f"{day}.npy" for src in ("m2", "m3aux", "m3bars")}
    hashes = {key: fingerprint(p) if p.is_file() else None for key, p in paths.items()}
    if bool(hashes["m2"]) != bool(hashes["m3aux"]):
        raise ValueError("Mismatched tapes")
    row = dict(
        date=day,
        period="seed" if day < EVAL else "evaluation",
        roll=roll_window(day),
        sources=hashes,
        observations=0,
        events=0,
        first=0,
    )
    if not hashes["m2"]:
        return row, None
    raw = load(data, day)
    row["observations"] = len(raw)
    if row["roll"]:
        return row, None
    frame = events(day, raw, data)
    if not len(frame):
        return row, None
    if not frame.date.eq(day).all():
        raise ValueError("Event outside its session")
    row.update(events=len(frame), first=int(frame.ordinal.eq(1).sum()))
    return row, frame


def _prices(args):
    from quant.m21_paths import paths

    day, data, group, sha, horizon = args
    if fingerprint(data / "m2" / f"{day}.npy") != sha:
        raise ValueError("Source tape changed after feature extraction")
    return paths(day, load(data, day), group, horizon=horizon)


def parallel(fn, args, workers):
    start = monotonic()
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        for i, out in enumerate(pool.map(fn, args, chunksize=8), 1):
            if i % 200 == 0:
                print(f"{fn.__name__} {i} dates in {monotonic() - start:.1f}s", flush=True)
            yield out


def population(home, data, workers):
    days = sessions(START, END)
    coverage, parts = zip(*parallel(_visits, ((day, data) for day in days), workers), strict=True)
    visits = pd.concat([p for p in parts if p is not None], ignore_index=True)
    if visits.duplicated(KEY).any() or not visits.sort_values(KEY).index.equals(visits.index):
        raise ArithmeticError("Event clocks are not sorted and unique")
    table(home, "events", visits)
    save(home, "coverage", list(coverage))
    print(f"{len(visits)} events, {sum(visits.ordinal > 1)} repeats", flush=True)


def price(home, data, workers, *, source=None, horizon=600, paired_only=False):
    source = source or home
    rows = json.loads((source / "coverage.json").read_text())
    hashes = {d["date"]: d["sources"]["m2"] for d in rows}
    events = read(source, "events")
    if paired_only:
        # Pair both signs even on neutral observations. No impact on trading signals.
        events = events.assign(d=1)
    tasks = (
        (day, data, group.reset_index(drop=True), hashes[day], horizon)
        for day, group in events[KEY + ["mark", "d", "r"]].groupby("date", sort=False)
    )
    paths = pd.concat(parallel(_prices, tasks, workers), ignore_index=True)
    if len(paths) != 4 * len(events) or paths.duplicated(KEY + ["delay", "side"]).any():
        raise ArithmeticError("Incomplete path matrix")
    table(home, "paths", paths)
    print(f"{len(paths)} paths", flush=True)


def train(home):
    from quant.m21_learn import fit

    scores, models = fit(read(home, "events"), read(home, "paths"))
    save(home, "fits", models)
    table(home, "scores", scores)
    print(f"{len(scores)} annual predictions", flush=True)


def compare(home, data):
    from quant.m21_account import replay
    from quant.m21_stats import stats

    days = sessions(EVAL, END)
    events, paths, scores = [evaluated(home, k) for k in ("events", "paths", "scores")]
    ledger, daily, accounts = replay(days, events, paths, scores, lambda day: load(data, day))
    table(home, "ledger", ledger)
    table(home, "daily", daily)
    save(home, "accounts", accounts)
    audit = stats(days, daily, events, paths, scores)
    save(home, "stats", audit)
    for k, b in audit["books"].items():
        print(k, [(b[z]["n"], b[z]["net"]) for z in ("6", "12")], flush=True)


def clock(home, data):
    from quant.m21_clock import audit

    events, scores, paths = [evaluated(home, k) for k in ("events", "scores", "paths")]
    save(home, "clock", audit(events, scores, paths, data=data))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--out", type=Path, default=HOME)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument(
        "--stage", choices=["events", "paths", "fit", "accounts", "clock", "all"], default="all"
    )
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("Use at least one worker")
    home = args.out
    home.mkdir(exist_ok=True, parents=True)
    if args.stage in ("events", "all"):
        population(home, args.data, args.workers)
    if args.stage in ("paths", "all"):
        price(home, args.data, args.workers)
    if args.stage in ("fit", "all"):
        train(home)
    if args.stage in ("accounts", "all"):
        compare(home, args.data)
    if args.stage in ("clock", "all"):
        clock(home, args.data)


if __name__ == "__main__":
    main()
