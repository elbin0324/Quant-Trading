"""Build the V14 market and reaction predictors on the private ES archives."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from quant import m13_execution, m14_features
from quant.m2_sim import read, sessions
from quant.m3_replay import tape
from quant.m5_panel import dump, write_table
from quant.m5_quality import roll_window
from quant.m13_signal import KEY
from quant.m14_features import COVERAGE, EVENTS, FEATURES, REQUIRED
from tools import m13_build

DATA = m13_build.DATA
STORE = Path("artifacts/m14_private")
PARTS = ("main", "grid", "seconds")
LAST_TRAIN = "2025-12-31"
IDS = [*KEY, "trigger"]
_FIELDS = list(dict.fromkeys([*IDS, *REQUIRED]))


def _path(part):
    if part not in PARTS:
        raise ValueError("Unknown feature partition")
    return STORE / f"features-{part}.parquet"


def _previous(day, prev):
    if prev is None or (date.fromisoformat(day) - date.fromisoformat(prev)).days > 4:
        return None
    path = DATA / "m2" / f"{prev}.npy"
    if not path.exists() or roll_window(prev):
        return None
    return m14_features.prior_cash(prev, read(path))


def _raw(day, seconds):
    if seconds:
        return tape(DATA, day, True)[0][:, :5]
    return read(DATA / "m2" / f"{day}.npy")


def _events(seconds):
    return m13_build.load(["seconds"] if seconds else m13_build.YEARS)


def daily(job):
    day, prev, seconds, events = job
    raw = _raw(day, seconds)
    prior = _previous(day, prev)
    grid, x = m14_features.observations(
        day, raw, events, prior, train=not seconds and day <= LAST_TRAIN
    )
    if len(grid):
        paths = m13_execution.paths(day, raw, grid)
        grid = pd.concat([grid, paths[["pts", "n_long_net", "n_short_net"]]], axis=1)
    return grid, pd.concat([events[IDS], x], axis=1)


def _save(part, frames):
    frame = pd.concat(frames, ignore_index=True)
    key = ["date", "trigger"] if part == "grid" else IDS[:-1]
    if frame.duplicated(key).any() or not np.isfinite(frame[list(FEATURES + EVENTS)]).all().all():
        raise ValueError("Invalid feature panel")
    write_table(_path(part), frame)
    report = {}
    for year, rows in frame.groupby(frame.date.str[:4]):
        available = rows[list(COVERAGE)].sum().astype(int).to_dict()
        report[year] = dict(rows=len(rows), dates=rows.date.nunique(), **available)
    dump(_path(part).with_suffix(".json"), report)
    print(part, len(frame), frame.date.nunique(), flush=True)


def build(workers=3):
    STORE.mkdir(parents=True, exist_ok=True)
    ordered = sessions()
    prev = dict(zip(ordered[1:], ordered[:-1], strict=True))
    start = monotonic()
    for seconds in (False, True):
        events = _events(seconds)[_FIELDS]
        days = {day: rows for day, rows in events.groupby("date")}
        empty = events.iloc[:0]
        jobs = [
            (day, prev.get(day), seconds, days.get(day, empty))
            for day in ordered
            if day in days
            or (
                not seconds
                and day <= LAST_TRAIN
                and not roll_window(day)
                and (DATA / "m2" / f"{day}.npy").exists()
            )
        ]
        grids, levels = [], []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for j, (grid, level) in enumerate(pool.map(daily, jobs, chunksize=4), 1):
                if len(grid):
                    grids.append(grid)
                if len(level):
                    levels.append(level)
                if j % 250 == 0 or j == len(jobs):
                    print(j, len(jobs), round(monotonic() - start, 1), flush=True)
        if sum(map(len, levels)) != len(events):
            raise ValueError("Missing event features")
        if not seconds:
            _save("grid", grids)
        _save("seconds" if seconds else "main", levels)


def load(part):
    """Keep all V13 event rows intact. Only the grid supplies non-event examples."""
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        frame = db.read_parquet(str(_path(part))).order("date,trigger").df()
    if part == "grid":
        if (frame.date > LAST_TRAIN).any() or (frame[list(EVENTS)] != 0).any().any():
            raise ValueError("Invalid training grid")
        return frame
    events = _events(part == "seconds")
    joined = events.merge(frame, how="left", on=IDS, validate="one_to_one")
    if len(joined) != len(frame) or joined[list(FEATURES + EVENTS)].isna().any().any():
        raise ValueError("Missing or extra level predictors")
    return joined


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    build(cli.parse_args().workers)
