"""Produce ES half-hour clocks and an audit of all scheduled slots."""

import argparse
from pathlib import Path

import pandas as pd

from quant import m5_quality
from quant.m2_sim import read, sessions
from quant.m17_clock import AUDIT, GRID, KEY, build_day

OUT = Path("artifacts/model17")


def build():
    audit, frames = [], []
    days = sessions()
    for day in days:
        path = Path("data/m2") / f"{day}.npy"
        raw = read(path) if not m5_quality.roll_window(day) and path.exists() else None
        day_rows = build_day(day, raw, audit=audit)
        if len(day_rows):
            frames.append(day_rows)
    clocks = pd.concat(frames, ignore_index=True)
    all_rows = pd.DataFrame(audit, columns=AUDIT)
    if (
        len(all_rows) != len(GRID) * len(days)
        or all_rows.duplicated(list(KEY)).any()
        or clocks.duplicated(list(KEY)).any()
    ):
        raise ValueError("Incomplete or ambiguous clock grid")
    valid = all_rows.loc[all_rows.status.eq("valid"), list(KEY)].reset_index(drop=True)
    pd.testing.assert_frame_equal(clocks[list(KEY)], valid, check_exact=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, frame in (("clock", clocks), ("clock-audit", all_rows)):
        frame.to_csv(
            OUT / f"{name}.csv.gz",
            index=False,
            compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
        )
    for period, rows in (
        ("seed", clocks[clocks.date < "2021"]),
        ("evaluation", clocks[clocks.date >= "2021"]),
    ):
        print(period, len(rows), rows.date.nunique(), "cash", rows.cash.sum())
    print(all_rows.status.value_counts().to_dict())


def replay():
    """Rebuild earlier cutoff prefixes on the first and last active date per year."""
    clocks = pd.read_csv(OUT / "clock.csv.gz", float_precision="round_trip")
    dates = clocks.groupby(clocks.date.str[:4]).date
    sample = sorted(set(dates.min()) | set(dates.max()))
    checks = 0
    for day in sample:
        raw = read(Path("data/m2") / f"{day}.npy")
        expected = clocks[clocks.date.eq(day)].reset_index(drop=True)
        for cutoff in expected.s:
            prefix = build_day(day, raw[raw[:, 0] <= cutoff])
            pd.testing.assert_frame_equal(
                prefix, expected.loc[expected.s <= cutoff], check_exact=True
            )
            checks += 1
    print(f"Reproduced all earlier clocks on {len(sample)} dates at {checks} cutoffs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replay", action="store_true", help="Check truncated tapes without rebuilding"
    )
    if parser.parse_args().replay:
        replay()
    else:
        build()
