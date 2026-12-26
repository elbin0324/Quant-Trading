"""Replay private predictor prefixes from the ES tapes, without execution labels."""

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from quant import m12_context, m13_signal, m14_features
from quant.m2_sim import sessions
from quant.m3_replay import context
from quant.m5_panel import dump
from quant.m14_features import COVERAGE, EVENTS, FEATURES, REQUIRED
from tools.m14_features import DATA, IDS, PARTS, STORE, _previous, _raw, load

PREDICTORS = list(FEATURES + EVENTS + COVERAGE)
GRID_KEY = ["date", "trigger", "mark", "current_atr"]


def _replay(job):
    part, day, prev, expected = job
    seconds = part == "seconds"
    raw = _raw(day, seconds)
    bars = context(DATA, "m3bars", day)
    prior = _previous(day, prev)
    clocks = expected.trigger.unique()
    for clock in clocks:
        seen = raw[raw[:, 0] <= clock]
        if part == "grid":
            grid, _ = m14_features.observations(
                day, seen, pd.DataFrame(columns=REQUIRED), prior, train=True
            )
            result = grid.loc[grid.trigger == clock, GRID_KEY + PREDICTORS]
        else:
            signals = m13_signal.events(day, seen)
            rows = signals[signals.trigger == clock]
            rows = m13_signal.screen(day, seen, rows, seconds=seconds)
            complete = None if bars is None else bars[60 * (bars[:, 0] + 1) + 2 <= clock]
            market = m12_context.features(day, seen, rows, complete, (), seconds=seconds)
            _, predictors = m14_features.observations(
                day, seen, pd.concat([rows, market], axis=1), prior
            )
            result = pd.concat([rows[IDS], predictors[PREDICTORS]], axis=1)
        target = expected.loc[expected.trigger == clock]
        pd.testing.assert_frame_equal(
            result.reset_index(drop=True), target.reset_index(drop=True), check_exact=True
        )
    return len(clocks), len(expected)


def _days(frame, seconds):
    dates = frame.date.drop_duplicates()
    if seconds:
        return sorted(dates)
    return sorted(set(dates.groupby(dates.str[:4]).agg(["first", "last"]).to_numpy().ravel()))


def verify(workers=3):
    schedule = sessions()
    prev = dict(zip(schedule[1:], schedule[:-1], strict=True))
    report, clocks = {}, []
    for part in PARTS:
        keys = GRID_KEY if part == "grid" else IDS
        frame = load(part)[keys + PREDICTORS]
        days = _days(frame, part == "seconds")
        if part != "seconds":
            clocks.append(frame.set_index(["date", "trigger"])[list(FEATURES + COVERAGE)])
        jobs = [(part, day, prev.get(day), frame.loc[frame.date == day]) for day in days]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            checks, rows = np.sum(list(pool.map(_replay, jobs)), axis=0)
        report[part] = dict(days=len(days), cutoffs=int(checks), rows=int(rows))
        print(part, report[part], flush=True)
    events, grid = clocks
    matched = events.loc[events.index.isin(grid.index)]
    pd.testing.assert_frame_equal(matched, grid.loc[matched.index], check_exact=True)
    report["shared_rows"] = len(matched)
    report["shared_clocks"] = matched.index.nunique()
    print("shared_rows", len(matched), "shared_clocks", report["shared_clocks"], flush=True)
    dump(STORE / "features-check.json", report)
    return report


if __name__ == "__main__":
    verify()
