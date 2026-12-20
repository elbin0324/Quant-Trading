"""Reconstruct private structural reactions and their counterfactual executions."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from quant import m5_quality, m12_context, m13_execution, m13_signal
from quant.m2_sim import read
from quant.m3_daily import past
from quant.m3_replay import context, tape
from quant.m5_panel import dump, write_table
from quant.m12_account import ID
from tools.m12_build import DATA, YEARS, dates

STORE = Path("artifacts/m13_private")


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
    raw = m13_signal.events(day, a, audit=counts)
    if raw.empty:
        return counts, None
    e = m13_signal.screen(day, a, raw, seconds=seconds).reset_index(drop=True)
    counts.update(quality_excluded=len(raw) - len(e))
    if e.empty:
        return counts, None
    x = m12_context.features(
        day, a, e, context(DATA, "m3bars", day), past(DATA, day), seconds=seconds
    )
    paths = m13_execution.paths(day, a, e)
    if not (e.index.equals(x.index) and e.index.equals(paths.index)):
        raise ValueError("Mismatched event alignment")
    joined = pd.concat([e, x, paths], axis=1, verify_integrity=True)
    if not np.isfinite(joined[list(m13_signal.FEATURES)].to_numpy(float)).all():
        raise ValueError("Invalid feature matrix")
    counts.update(eligible=len(joined), active=1)
    counts.update(joined.kind)
    return counts, joined


def build(parts, workers):
    STORE.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    with ProcessPoolExecutor(workers) as pool:
        for part in parts:
            seconds = part == "seconds"
            days = [d for d in dates(seconds) if seconds or d.startswith(part)]
            counts, rows, by_day = Counter(), [], {}
            batch = pool.map(daily, [(d, seconds) for d in days], chunksize=4)
            for day, (audit, frame) in zip(days, batch, strict=True):
                counts.update(audit)
                by_day[day] = dict(audit)
                if frame is not None:
                    rows.append(frame)
            out = pd.concat(rows, ignore_index=True)
            if out.duplicated(ID).any() or len(out) != counts["eligible"]:
                raise ValueError("Invalid event population")
            write_table(STORE / (part + ".parquet"), out)
            dump(STORE / (part + ".json"), dict(counts=counts, days=by_day))
            print(
                part,
                round(monotonic() - start, 1),
                counts["eligible"],
                counts["active"],
                flush=True,
            )


def load(parts):
    import duckdb

    files = [str(STORE / (p + ".parquet")) for p in parts]
    with duckdb.connect(config={"threads": 2}) as conn:
        result = conn.read_parquet(files, union_by_name=True).order("date,trigger,s,d,stage").df()
    if result.duplicated(ID).any():
        raise ValueError("Duplicate decision")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--parts", nargs="+", choices=YEARS + ["seconds"], default=YEARS + ["seconds"])
    args = cli.parse_args()
    build(args.parts, args.workers)
