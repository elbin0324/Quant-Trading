"""Rebuild and verify the private Model 8 expiry maps without opening any outcomes."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from quant.m3_context import project
from quant.m6_levels import load_walls
from quant.m8_options import (
    BUCKETS,
    CLOCKS,
    CLOSE,
    LAG,
    OPEN,
    ROOT,
    changes,
    concentrations,
    features,
)
from quant.sp_gamma import Surface
from quant.sp_setup import C
from quant.v1_panel import lagged, load


def verify_day(day, surface, older, data):
    """Confirm both earlier caches from the underlying raw observations, including omissions."""
    name = f"{day}.npy"
    tape = np.load(data / "m2" / name, allow_pickle=False)
    aux = np.load(data / "m3aux" / name, allow_pickle=False)
    if len(tape) != len(aux) or np.any(np.diff(tape[:, 0]) <= 0):
        raise ValueError(f"Unaligned tape on {day}")
    source = data / "m3walls" / name
    prior = load_walls(day, data)
    if surface is None:
        if prior is not None or source.is_file():
            raise ValueError(f"Unexpected cached day {day}")
        return None
    rebuilt = project(surface, tape, aux[:, 1])
    slots = np.flatnonzero(np.isfinite(rebuilt).all(axis=1))
    if not len(slots):
        if prior is not None or source.is_file():
            raise ValueError(f"Unexpected cached day {day}")
        return None
    if prior is None or not np.allclose(
        rebuilt, np.load(source, allow_pickle=False), equal_nan=True, rtol=1e-12, atol=1e-12
    ):
        raise ValueError(f"Model 3 option clocks changed on {day}")
    # Use the last strictly earlier observation on both tapes. No nearest-neighbor lookup.
    pos = tape[:, 0].searchsorted(CLOCKS[slots]) - 1
    stamps, es = tape[pos, :2].T
    ages = CLOCKS[slots] - stamps
    spots = aux[pos, 1]
    if (
        np.any((pos < 0) | (ages < 1) | (ages > 6))
        or str(prior["recent"]) != surface.asof
        or str(prior["older"]) != older.asof
        or not older.asof < surface.asof < day
        or not np.array_equal(slots, np.flatnonzero(np.isfinite(prior["stamp"])))
        or not np.array_equal(stamps, prior["stamp"][slots])
        or not np.array_equal(es, prior["es"][slots])
        or not np.array_equal(spots, prior["spot"][slots])
        or not np.array_equal(prior["basis"][slots], rebuilt[slots, 1] - 10 * rebuilt[slots, 8])
    ):
        raise ValueError(f"Model 6 option clock or basis changed on {day}")
    strikes, values = concentrations(surface, slots, spots)
    calls, puts = values.sum(axis=1).transpose(2, 0, 1)
    total = (calls + puts).sum(axis=1)
    if (
        not np.array_equal(strikes, prior["strikes"])
        or not np.allclose(puts, prior["puts"][slots], rtol=1e-12, atol=1e-12)
        or not np.array_equal(strikes[calls.argmax(axis=1)], rebuilt[slots, 7])
        or not np.array_equal(strikes[puts.argmax(axis=1)], rebuilt[slots, 8])
        or not np.allclose(np.log(total), rebuilt[slots, 6], rtol=1e-12, atol=1e-12)
        or not np.allclose(
            (calls - puts).sum(axis=1) / total, rebuilt[slots, 5], atol=1e-12, rtol=1e-12
        )
        or not np.allclose(
            values[:, 0].sum(axis=(1, 2)) / total, rebuilt[slots, 4], atol=1e-12, rtol=1e-12
        )
    ):
        raise ValueError(f"Strike or expiry reconstruction failed on {day}")
    return dict(
        day=day,
        older=older.asof,
        recent=surface.asof,
        slots=slots,
        stamps=stamps,
        spots=spots,
        basis=prior["basis"][slots],
        strikes=strikes,
        values=values,
    )


def build(data=Path("data"), out=ROOT):
    days, paths = load(data)
    out.mkdir(parents=True, exist_ok=False)
    previous = None
    mapped = []
    counts = Counter()
    ages = Counter()
    for day, book, older in lagged(days, paths):
        if (data / "m3aux" / f"{day}.npy").is_file():
            surface = None
            if previous is not None and len(previous) == 390:
                surface = Surface.prepare(day, previous[-1, C], book, older)
            result = verify_day(day, surface, older, data)
            if result is not None:
                np.savez(out / f"{day}.npz", **result)
                mapped.append(day)
                counts[day[:4]] += 1
                counts["maps"] += len(result["slots"])
                ages.update((CLOCKS[result["slots"]] - result["stamps"]).astype(int).tolist())
                for bucket, weight in zip(
                    BUCKETS, result["values"].sum(axis=(2, 3)).T, strict=True
                ):
                    counts[bucket] += int((weight > 0).sum())
        previous = days[day]
    for directory, suffix in (("m3walls", "*.npy"), ("m6walls", "*.npz")):
        if sorted(p.stem for p in (data / directory).glob(suffix)) != mapped:
            raise ValueError(f"Different mapped dates in {directory}")
    audit = dict(days=mapped, counts=dict(counts), age_seconds=dict(ages))
    (out / "manifest.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    return dict(dates=len(mapped), counts=dict(counts), age_seconds=dict(ages))


def coverage(offers, data=Path("data"), folder=ROOT):
    """Independently rejoin Model 3 release times to offers. Never use a fill or target."""
    x = features(offers, folder)
    known = x.o_known.to_numpy(bool)
    pair = x.o_prev.to_numpy(bool)
    zero = x.o_zero.to_numpy(bool)
    if x.loc[~known].to_numpy().any() or changes(x).loc[~pair].to_numpy().any():
        raise ValueError("Unexpected values outside observation window")
    if not np.allclose(x.filter(regex="_share$").sum(axis=1), known, rtol=0, atol=1e-12):
        raise ValueError("Expiry groups do not sum to the gross")
    mix = x.filter(regex="_mix$").sum(axis=1).to_numpy()
    share = x.o_zero_share.to_numpy()
    clock = offers.trigger.to_numpy()
    cash = (clock >= OPEN) & (clock < CLOSE)
    wanted = np.zeros(len(x), dtype=bool)
    revisions = wanted.copy()
    for day, ids in offers.groupby("date").indices.items():
        file = data / "m3walls" / f"{day}.npy"
        if not file.is_file():
            continue
        maps = np.load(file, allow_pickle=False)
        valid = np.isfinite(maps).all(axis=1)
        rows = ids[cash[ids] & (clock[ids] >= CLOCKS[1] + LAG)]
        slots = np.searchsorted(CLOCKS + LAG, clock[rows], side="right") - 1
        wanted[rows] = valid[slots]
        revisions[rows] = valid[slots] & valid[slots - 1]
        seen = valid[slots]
        old = maps[slots[seen]]
        if (
            not np.allclose(mix[rows[seen]], old[:, 5], rtol=0, atol=1e-12)
            or not np.allclose(share[rows[seen]], old[:, 4], rtol=0, atol=1e-12)
            or not np.array_equal(zero[rows[seen]], old[:, 4] > 0)
        ):
            raise ValueError(f"Expiry estimates differ from the original map on {day}")
    if not np.array_equal(wanted, known) or not np.array_equal(revisions, pair):
        raise ValueError("Option offer timing mismatch")
    return dict(
        all=len(x),
        cash=int(cash.sum()),
        mapped=int(known.sum()),
        days=offers.date[known].nunique(),
        adjacent=int(pair.sum()),
        adjacent_days=offers.date[pair].nunique(),
        zero=int(zero.sum()),
        zero_days=offers.date[zero].nunique(),
    )


def audit(panels, years, data=Path("data"), folder=ROOT):
    import duckdb

    columns = "date, trigger, trigger_mark, price, atr, d, plan"
    with duckdb.connect(config={"threads": 1}) as db:
        return {
            year: coverage(
                db.read_parquet(str(panels / f"{year}.parquet")).select(columns).df(), data, folder
            )
            for year in years
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=ROOT)
    parser.add_argument(
        "--coverage", action="store_true", help="Check prebuilt maps against Model 8 offers"
    )
    parser.add_argument("--panels", type=Path, default=ROOT.parent)
    parser.add_argument("--years", nargs="+", type=int, default=list(range(2020, 2027)))
    args = parser.parse_args()
    if args.coverage:
        result = audit(args.panels, args.years, args.data, args.out)
    else:
        result = build(args.data, args.out)
    print(json.dumps(result, sort_keys=True))
