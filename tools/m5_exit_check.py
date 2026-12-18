"""Audit stored Model 5 exit fields against a scalar replay. Report counts only."""

import argparse
import json
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from quant.m5_exits import distance, eligible, single

FIELDS = ("entry_s", "entry", "exit_s", "exit", "reason", "stop", "stop_trigger_s", "gross")
STORE = Path("artifacts/m5panels")
DATA = Path("data")


def observations(day, seconds):
    """Read only the original session clock and ES marks from the private arrays."""
    source = DATA / ("m3_second" if seconds else "m2") / (day + ".npy")
    a = np.load(source, allow_pickle=False)[:, :2]
    if seconds:
        a = a[a[:, 0] < 82800]
    t, p = a.T
    if (
        not len(t)
        or not np.isfinite(a).all()
        or (t % 1).any()
        or t[0] < 0
        or t[-1] >= 82800
        or (np.diff(t) <= 0).any()
        or (p <= 0).any()
        or (p % 0.25).any()
    ):
        raise ValueError(f"Invalid session marks in {source}")
    return t.astype(int).tolist(), p.tolist()


def check(job):
    import duckdb

    year, mode = job
    seconds, grid = mode == "seconds", mode == "grid"
    name = "seconds" if seconds else f"{year}-{mode}"
    count = json.loads((STORE / f"{year}.json").read_text())["grid" if grid else "pairs"]
    columns = ["date", "s", "minutes", "pts", "g_atr" if grid else "x_atr"]
    if not grid:
        columns.append("mark")
    runs = []
    for delay, prefix in ((6, ""), (12, "slow_")):
        if grid and delay == 12:
            continue
        for sign, label in ((1, "long"), (-1, "short")):
            fields = ("gross",) if grid else FIELDS
            runs.append((sign, delay, len(columns), fields))
            columns.extend(label if grid else f"{prefix}{label}_{field}" for field in fields)
    projection = ", ".join(f'"{key}"' for key in columns)
    previous = last_day = None
    n = 0
    with duckdb.connect(config={"threads": 1}) as db:
        cursor = db.execute(
            f"SELECT {projection} FROM read_parquet(?) ORDER BY date, s, minutes",
            [str(STORE / f"{name}.parquet")],
        )
        while batch := cursor.fetchmany(2048):
            for row in batch:
                day, s, minutes, pts, atr = row[:5]
                key = day, s, minutes
                if previous is not None and key <= previous:
                    raise ValueError(f"Duplicate or out-of-order row in {name} at {key}")
                previous = key
                if day != last_day:
                    if not seconds and not day.startswith(str(year) + "-"):
                        raise ValueError(f"Unexpected date in {name} at {key}")
                    t, p = observations(day, seconds)
                    last_day = day
                i = bisect_left(t, s)
                if i == len(t) or t[i] != s or (not grid and p[i] != row[5]):
                    raise ValueError(f"Signal not aligned with raw tape in {name} at {key}")
                if not eligible(day, s, minutes) or distance(atr, minutes) != pts:
                    raise ValueError(f"Ineligible or incorrect distance in {name} at {key}")
                for sign, delay, offset, fields in runs:
                    actual = single(day, t, p, i, minutes, pts, sign, delay)
                    for j, field in enumerate(fields, offset):
                        if actual[field] != row[j]:
                            raise ValueError(f"Mismatch in {name} at {key} for {columns[j]}")
                n += 1
    if n != count:
        raise ValueError(f"Unexpected pair count in {name}: {n} != {count}")
    totals = Counter(
        pairs=n, paths=n * len(runs), fields=n * sum(len(fields) for *_, fields in runs)
    )
    return name, mode, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    jobs = [(year, "events") for year in range(2020, 2027)]
    jobs.append(("seconds", "seconds"))
    jobs.extend((year, "grid") for year in range(2020, 2027))
    by_mode = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name, mode, counts in pool.map(check, jobs):
            by_mode.setdefault(mode, Counter()).update(counts)
            print(name, dict(counts), flush=True)
    print(json.dumps(dict(mismatches=0, checked=by_mode), sort_keys=True))


if __name__ == "__main__":
    main()
