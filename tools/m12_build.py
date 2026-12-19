"""Rebuild the private first-return panels. Run from the repository root."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from quant import m5_quality, m12_context, m12_execution, m12_swing
from quant.m2_sim import read, sessions
from quant.m3_daily import past
from quant.m3_replay import context, tape
from quant.m5_panel import dump, write_table

DATA = Path("data")
STORE = Path("artifacts/m12_private")
KEY = ["date", "s", "d", "stage"]
YEARS = [str(y) for y in range(2020, 2027)]


def screen(events, quality):
    """An interrupted watch can drop a check. A future check cannot drop a parent."""
    if not events.index.equals(quality.index) or events.duplicated(KEY).any():
        raise ValueError("Ambiguous event keys or quality alignment")
    parent = events.stage.eq(0)
    if not (parent == events.trigger.eq(events.s)).all():
        raise ValueError("Invalid first-touch clock")
    usable = quality.ok & (quality.ok & parent).groupby(
        [events[k] for k in KEY[:-1]], sort=False
    ).transform("any")
    return events.loc[usable].assign(quality=quality.quality[usable]).reset_index(drop=True)


def dates(seconds=False):
    if not seconds:
        return list(sessions())
    available = {p.stem for p in (DATA / "m3_second").glob("????-??-??.npy")}
    return [d for d in sessions() if d in available]


def daily(job):
    day, seconds = job
    counts = Counter(scheduled=1)
    if m5_quality.roll_window(day):
        counts["roll"] = 1
        return counts, None
    if seconds:
        a = tape(DATA, day, True)[0][:, :5]
    else:
        path = DATA / "m2" / f"{day}.npy"
        if not path.exists():
            counts["missing"] = 1
            return counts, None
        a = read(path)
    counts.update(tapes=1, observations=len(a))
    e = m12_swing.events(day, a)
    counts["contacts"] = int(e.stage.eq(0).sum())
    q = m5_quality.assess(day, a, a[:, 0].searchsorted(e.trigger), seconds=seconds)
    counts.update(q.quality)
    e = screen(e, q)
    if e.empty:
        return counts, None
    fields = m12_context.features(
        day, a, e, context(DATA, "m3bars", day), past(DATA, day), seconds=seconds
    )
    if not np.isfinite(fields.to_numpy()).all():
        raise ValueError(f"Incomplete context on {day}")
    labels = m12_execution.paths(day, a, e)
    if not (fields.index.equals(e.index) and labels.index.equals(e.index)):
        raise ValueError("Lost event alignment")
    counts.update(parents=int(e.stage.eq(0).sum()), rechecks=int(e.stage.sum()), active=1)
    frame = pd.concat([e, fields, labels], axis=1, verify_integrity=True)
    return counts, frame.sort_values(KEY, ignore_index=True)


def build(parts, workers):
    STORE.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    with ProcessPoolExecutor(workers) as pool:
        for part in parts:
            seconds = part == "seconds"
            days = [d for d in dates(seconds) if seconds or d.startswith(part)]
            counts, rows, by_day = Counter(), [], {}
            batch = pool.map(daily, [(d, seconds) for d in days], chunksize=4)
            for d, (audit, frame) in zip(days, batch, strict=True):
                counts.update(audit)
                by_day[d] = dict(audit)
                if frame is not None:
                    rows.append(frame)
            out = pd.concat(rows, ignore_index=True)
            if out.duplicated(KEY).any() or len(out) != counts["parents"] + counts["rechecks"]:
                raise ValueError("Inconsistent panel")
            write_table(STORE / (part + ".parquet"), out)
            dump(STORE / (part + ".json"), dict(counts=counts, days=by_day))
            print(part, round(monotonic() - start, 1), dict(counts), flush=True)


def load(parts):
    import duckdb

    files = [str(STORE / (name + ".parquet")) for name in parts]
    with duckdb.connect(config={"threads": 2}) as conn:
        result = conn.read_parquet(files, union_by_name=True).order("date,s,d,stage").df()
    if result.duplicated(KEY).any():
        raise ValueError("Duplicate decision key")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--parts", nargs="+", choices=YEARS + ["seconds"], default=YEARS + ["seconds"])
    args = cli.parse_args()
    build(args.parts, args.workers)
