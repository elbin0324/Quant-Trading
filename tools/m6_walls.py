"""Reprice every SPY put strike at the published Model 3 map clocks. Private data only."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from quant.sp_gamma import Surface
from quant.sp_setup import C
from quant.v1_panel import lagged, load


def valuations(surface, older, tape, spots, maps):
    """Store fixed-strike values, including blanks wherever a five-minute map is absent."""
    if not older < surface.asof < surface.day:
        raise ValueError("Both option books must predate the session")
    if maps.shape != (78, 9) or spots.shape != (len(tape),):
        raise ValueError("Expected aligned quotes and a 78-slot Model 3 map")
    k = np.flatnonzero(np.isfinite(maps).all(axis=1))
    if not len(k) or k[0] == 0:
        raise ValueError("Expected complete maps starting no earlier than 09:35")
    boundaries = 55800 + 300 * k
    previous = tape[:, 0].searchsorted(boundaries) - 1
    if (previous < 0).any() or (boundaries - tape[previous, 0] > 6).any():
        raise ValueError("Missing pre-publication quote")
    spot = spots[previous]
    tab = surface.reprice(5 * k, spot)
    puts = tab["puts"]
    if (
        not np.array_equal(maps[k, 7], tab["call_wall"])
        or not np.array_equal(maps[k, 8], tab["put_wall"])
        or not np.allclose(maps[k, 3], puts.max(1) / puts.sum(1), atol=1e-12, rtol=0)
    ):
        raise ValueError(f"Chain or spot disagrees with Model 3 on {surface.day}")

    def expand(values):
        rows = np.full((78, *values.shape[1:]), np.nan)
        rows[k] = values
        return rows

    return dict(
        day=surface.day,
        recent=surface.asof,
        older=older,
        strikes=tab["levels"],
        puts=expand(puts),
        stamp=expand(tape[previous, 0]),
        es=expand(tape[previous, 1]),
        spot=expand(spot),
        basis=expand(maps[k, 1] - 10 * maps[k, 8]),
        call_wall=expand(tab["call_wall"]),
    )


def build(data, out):
    """Use the two preceding scheduled full SPY sessions, as in m3_context.surfaces."""
    days, paths = load(data)
    out.mkdir(exist_ok=False, parents=True)
    previous = None
    counts = Counter()
    for day, book, older in lagged(days, paths):
        file = day + ".npy"
        source = data / "m3walls" / file
        if source.is_file():
            if previous is None or len(previous) != 390:
                raise ValueError(f"Missing prior SPY close on {day}")
            surface = Surface.prepare(day, previous[-1, C], book, older)
            if surface is None:
                raise ValueError(f"Missing lagged SPY options on {day}")
            maps = np.load(source, allow_pickle=False)
            tape = np.load(data / "m2" / file, allow_pickle=False)
            spots = np.load(data / "m3aux" / file, allow_pickle=False)[:, 1]
            cache = valuations(surface, older.asof, tape, spots, maps)
            np.savez_compressed(out / f"{day}.npz", **cache)
            counts["maps"] += int(np.isfinite(cache["spot"]).sum())
            counts[day[:4]] += 1
        previous = days[day]
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    print(build(args.data, args.out or args.data / "m6walls"))
