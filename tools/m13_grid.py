"""Build historical market samples and decision inputs for the direction comparison."""

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from quant import m5_quality, m13_execution
from quant.m2_sim import read, sessions
from quant.m5_panel import write_table
from quant.m13_grid import FEATURES, KEY, observations
from tools.m13_build import DATA, STORE, YEARS

PARTS = ("grid", "event_prior")
CUTOFF = "2025-10-01"


def _events():
    """Read decision clocks only, including ties once per distinct second."""
    import duckdb

    files = [str(STORE / (part + ".parquet")) for part in YEARS[1:]]
    with duckdb.connect(config={"threads": 1}) as db:
        clocks = db.read_parquet(files).project("date,trigger").distinct().df()
    return clocks.groupby("date").trigger.agg(list).to_dict()


def daily(job):
    day, clocks = job
    path = DATA / "m2" / f"{day}.npy"
    if m5_quality.roll_window(day) or not path.exists():
        if clocks:
            raise ValueError(f"Unexpected decision on excluded date {day}")
        return None, None
    raw = read(path)
    grid, events = observations(day, raw, clocks, train=day < CUTOFF)
    if len(grid):
        outcomes = m13_execution.paths(day, raw, grid)
        grid = pd.concat([grid, outcomes[["pts", "n_long_net", "n_short_net"]]], axis=1)
    return grid, events


def build(workers):
    clocks = _events()
    jobs = [(day, clocks.get(day, [])) for day in sessions() if day < CUTOFF or day in clocks]
    groups = ([], [])
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for frames in pool.map(daily, jobs, chunksize=4):
            for group, frame in zip(groups, frames, strict=True):
                if frame is not None and len(frame):
                    group.append(frame)
    for part, group in zip(PARTS, groups, strict=True):
        result = pd.concat(group, ignore_index=True)
        if result.duplicated(KEY).any() or not np.isfinite(result[list(FEATURES)]).all().all():
            raise ValueError("Ambiguous prior predictors")
        if part == "event_prior" and len(result) != sum(map(len, clocks.values())):
            raise ValueError("Missing reaction clocks")
        write_table(STORE / (part + ".parquet"), result)
        print(part, len(result), result.date.nunique(), flush=True)


def load(part):
    import duckdb

    if part not in PARTS:
        raise ValueError("Unknown prior table")
    with duckdb.connect(config={"threads": 1}) as db:
        return db.read_parquet(str(STORE / (part + ".parquet"))).order("date,trigger").df()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    build(cli.parse_args().workers)
