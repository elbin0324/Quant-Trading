"""Build or check the V16 contact-time ES structure table. See docs/m16-structure.md."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m15_learn import initial_visits
from quant.m16_structure import FEATURES, GRID, INPUT, KEY, features

SOURCE = Path("artifacts/model15/timing.csv.gz")
OUT = Path("artifacts/model16/structure.csv.gz")


def sample():
    digest = json.loads(SOURCE.with_name("sha256.json").read_text())[SOURCE.name]
    if sha256(SOURCE.read_bytes()).hexdigest() != digest:
        raise ValueError("Unexpected V15 visit source")
    rows = pd.read_csv(SOURCE, usecols=INPUT, float_precision="round_trip")
    return initial_visits(rows)


def build(rows, data=Path("data/m2")):
    """Recompute every visit on the first and last active date per year from a tape prefix."""
    dates = rows.groupby(rows.date.str[:4]).date
    replay = set(dates.min()) | set(dates.max())
    parts, checks = [], 0
    for day, visits in rows.groupby("date"):
        raw = read(data / f"{day}.npy")
        block = features(day, raw, visits)
        if day in replay:
            for s, same in visits.groupby("s"):
                truncated = features(day, raw[raw[:, 0] <= s], same)
                pd.testing.assert_frame_equal(truncated, block.loc[same.index], check_exact=True)
                checks += len(same)
        parts.append(block)
    print(f"Reproduced {checks} visits from truncated tapes on {len(replay)} dates")
    frame = pd.concat(parts, verify_integrity=True) if parts else pd.DataFrame(columns=FEATURES)
    return rows[list(KEY)].join(frame, validate="1:1")


def validate(rows, panel):
    """Check the complete V15 key set, feature domains and exact round-grid test."""
    if list(panel) != [*KEY, *FEATURES] or panel.duplicated(list(KEY)).any():
        raise ValueError("Ambiguous structure panel")
    pd.testing.assert_frame_equal(panel[list(KEY)], rows[list(KEY)], check_exact=True)
    x = panel[list(FEATURES)]
    tests, known = x.h_history_tests, x.h_history_known
    rounded = abs(rows.level - GRID * (rows.level / GRID).round()) <= rows.band
    if (
        not np.isfinite(x.to_numpy(float)).all()
        or x.abs().gt(4).any().any()
        or x.filter(like="h_wick_").abs().gt(1).any().any()
        or not x.h_overlap.between(0, 1).all()
        or x.h_range_5m.lt(0).any()
        or not x.h_history_coverage.between(0, 1, inclusive="right").all()
        or not tests.isin(range(5)).all()
        or not known.isin(range(5)).all()
        or known.gt(tests).any()
        or x.h_history_balance.abs().gt(1).any()
        or x.h_history_balance[known.eq(0)].ne(0).any()
        or not x.h_history_last.isin([-1, 0, 1]).all()
        or not x.h_history_last.eq(0).equals(known.eq(0))
        or not x.h_confluence.isin(range(4)).all()
        or x.h_confluence.lt(x.h_round_near).any()
        or x.h_room_ahead.le(0).any()
        or x.h_room_behind.le(0).any()
        or not x.h_round_near.eq(rounded).all()
    ):
        raise ValueError("Invalid contact-time feature values")


def run(check=False):
    rows = sample()
    if not check:
        table = build(rows)
        validate(rows, table)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(
            OUT, index=False, compression={"method": "gzip", "compresslevel": 4, "mtime": 0}
        )
    table = pd.read_csv(OUT, float_precision="round_trip")
    validate(rows, table)
    for label, group in (
        ("2020", table.loc[table.date < "2021"]),
        ("2021 onward", table.loc[table.date >= "2021"]),
        ("2025 onward", table.loc[table.date >= "2025"]),
    ):
        print(
            label,
            dict(
                rows=len(group),
                dates=group.date.nunique(),
                full_history=group.h_history_coverage.eq(1).sum().item(),
                prior_tests=group.h_history_tests.gt(0).sum().item(),
                resolved=group.h_history_known.gt(0).sum().item(),
                any_reference=group.h_confluence.gt(0).sum().item(),
                round_reference=group.h_round_near.sum().item(),
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate published tables only")
    run(parser.parse_args().check)
