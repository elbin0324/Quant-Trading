"""Create private, matched counterfactual outcomes on the ES tape, by execution delay."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from time import monotonic

import duckdb
import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m3_replay import tape
from quant.m5_panel import write_table
from quant.m6_panel import DATA
from quant.m9_exit import EXITS, replay
from tools import m8_panel, m9_events

ROOT = m9_events.ROOT
KEY = m9_events.ORDER
PATH = "stop_pts target_pts max_minutes anchor clipped entry_s entry exit_s exit stop target barrier_s reason gross low high intra_drawdown".split()


def filename(year, delay):
    return ROOT / f"{year}-paths-{delay}.parquet"


def load_paths(years, delay, panel):
    paths = [str(filename(y, delay)) for y in years]
    with duckdb.connect(config={"threads": 1}) as db:
        raw = db.read_parquet(paths).order(",".join(KEY)).df()
    if not raw[KEY].equals(panel[KEY]) or raw.duplicated(KEY).any():
        raise ValueError("Counterfactual alignment")
    return {name: raw[[name + "_" + k for k in PATH]].set_axis(PATH, axis=1) for name in EXITS}


def check_old(year, tab):
    """An M8 decision must have the same symmetric long payoff and clocks on our base path."""
    old = m8_panel.load([year])
    z = tab.set_index(KEY).loc[pd.MultiIndex.from_frame(old[KEY])]
    for delay, pre in [(6, ""), (12, "slow_")]:
        earlier = old[pre + "reason"]
        reason = np.where(
            earlier.isin(["upper", "lower"]),
            np.where((earlier == "upper").to_numpy() == (z.side.to_numpy() == 1), "target", "stop"),
            earlier,
        )
        if not np.array_equal(z[f"{delay}_base_reason"], reason):
            raise ValueError("M8 path exits disagree")
        for key in ["exit_s", "exit", "barrier_s", "gross", "entry", "entry_s"]:
            before = old[pre + key].to_numpy(float)
            now = z[f"{delay}_base_{key}"].to_numpy(float)
            if key == "gross":
                now = now * z.side.to_numpy()
            if not np.array_equal(before, now, equal_nan=True):
                raise ValueError(f"{year} M8 {delay} {key}")
    return len(old)


def annual(year):
    start = monotonic()
    a = m9_events.load([year])
    if not a.index.equals(pd.RangeIndex(len(a))) or not a.date.is_monotonic_increasing:
        raise ValueError("Order")
    cols = [f"{name}_{key}" for name in EXITS for key in PATH]
    frames = {}
    for delay in (6, 12):
        values = []
        for day, g in a.groupby("date", sort=False):
            arr = (
                tape(DATA, day, True)[0] if year == "seconds" else read(DATA / "m2" / f"{day}.npy")
            )
            t, p = arr[:, 0].astype(int), arr[:, 1]
            for r in g[
                [
                    "date",
                    "s",
                    "trigger",
                    "trigger_mark",
                    "lo",
                    "hi",
                    "price",
                    "d",
                    "side",
                    "atr",
                    "plan",
                    "family",
                    "z_pts",
                ]
            ].itertuples(index=False):
                out = replay(t, p, r, delay)
                values.append(tuple(out[name].get(k) for name in EXITS for k in PATH))
        b = pd.DataFrame.from_records(values, columns=cols)
        for name in EXITS:
            for k in PATH:
                col = name + "_" + k
                if k != "reason":
                    b[col] = b[col].astype(float)
            v = b[name + "_reason"]
            if not v.isin(
                ["cancel", "unresolved", "stop", "target", "time", "gap", "trail", "stall"]
            ).all():
                raise ValueError("Exit reason")
            if not b[name + "_gross"].isna().equals(v.eq("unresolved")):
                raise ValueError("Missing outcome")
            for k in ("entry", "entry_s"):
                if not b[name + "_" + k].equals(b["base_" + k]):
                    raise ValueError("Different entry")
            if not b[name + "_stop_pts"].between(4, 20).all():
                raise ValueError("Missing planned widths")
        frames[delay] = b
    for name in EXITS:
        for key in PATH[:5]:
            col = name + "_" + key
            if not frames[6][col].equals(frames[12][col]):
                raise ValueError("Exit plan depends on execution")
    old = check_old(
        year,
        pd.concat(
            [a[KEY + ["side"]], *[b.add_prefix(str(d) + "_") for d, b in frames.items()]], axis=1
        ),
    )
    for delay, b in frames.items():
        write_table(filename(year, delay), pd.concat([a[KEY], b], axis=1))
    return year, len(a), old, round(monotonic() - start, 1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", choices=m9_events.YEARS, required=True)
    cli.add_argument("--workers", default=2, type=int)
    opts = cli.parse_args()
    with ProcessPoolExecutor(opts.workers) as pool:
        for result in pool.map(annual, opts.years):
            print(*result, flush=True)
