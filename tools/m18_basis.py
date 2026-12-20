"""Replay or reprice the frozen V15 pilot's scheduled endpoint comparison."""

import argparse
import csv
import gzip
import json
from collections import Counter
from itertools import groupby
from pathlib import Path

from quant import m18_basis as basis


def pilot(prior):
    coverage = json.loads((prior / "cadence-coverage.json").read_text())["days"]
    days = sorted(day for day, record in coverage.items() if not record.get("roll"))
    with gzip.open(prior / "cadence.csv.gz", "rt", newline="") as stream:
        events = sorted(
            (r["date"], int(r["s"]), int(r["d"]), int(float(r["visit"]) * 4))
            for r in csv.DictReader(stream)
            if r["arm"] == "one"
        )
    expected = Counter({day: coverage[day]["one"]["eligible"] for day in days})
    if Counter(r[0] for r in events) != expected:
        raise ValueError("Pilot file disagrees with scheduled coverage")
    return days, events


def ticks(path):
    import numpy as np

    data = np.load(path, allow_pickle=False)
    if data.ndim != 2 or data.shape[1] != 5:
        raise ValueError("Expected ES and MES one-second bars")
    seconds, es, _, mes, _ = data.T
    observed = np.r_[es, mes[~np.isnan(mes)]]
    if (
        not np.isfinite(seconds).all()
        or (seconds % 1).any()
        or (np.diff(seconds) <= 0).any()
        or not np.isfinite(observed).all()
        or (observed <= 0).any()
        or (observed % 0.25).any()
    ):
        raise ValueError("Invalid timestamp or price")
    return {
        int(s): (int(a * 4), None if np.isnan(b) else int(b * 4))
        for s, a, b in zip(seconds, es, mes, strict=True)
    }


def rebuild(events, data):
    for day, block in groupby(events, key=lambda r: r[0]):
        tape = ticks(data / f"{day}.npy")
        for _, s, d, visit in block:
            if s not in tape or tape[s][0] != visit:
                raise ValueError("Contact differs from frozen ES print")
            for delay in basis.FEES:
                yield basis.measure(tape, day, s, d, delay)


def run(root, prior, data=None):
    days, events = pilot(prior)
    csv_path = root / "basis.csv"
    if data is None:
        with csv_path.open(newline="") as stream:
            rows = [basis.decode(r) for r in csv.DictReader(stream)]
    else:
        rows = list(rebuild(events, data))
    report = basis.study(rows, [r[:3] for r in events], days)
    root.mkdir(parents=True, exist_ok=True)
    if data is not None:
        with csv_path.open("w", newline="") as stream:
            out = csv.DictWriter(stream, fieldnames=basis.FIELDS, lineterminator="\n")
            out.writeheader()
            out.writerows(rows)
    (root / "basis.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    parser.add_argument("--prior", type=Path, default=Path("artifacts/model15"))
    parser.add_argument("--data", type=Path, default=Path("data/m3_second"))
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    run(args.root, args.prior, args.data if args.rebuild else None)
