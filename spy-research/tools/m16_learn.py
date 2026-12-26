"""Build the V16 annual first-visit tree estimates from published tables."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m16_learn import CONTEXT, DESIGNS, ID, STRUCTURE, WIDE, forecasts, panel


def run(root, previous):
    def read(name, fields):
        return pd.read_csv(
            root / f"{name}.csv.gz", usecols=[*ID, *fields], float_precision="round_trip"
        )

    timing = pd.read_csv(previous / "timing.csv.gz", float_precision="round_trip")
    frame = panel(
        timing, read("structure", STRUCTURE), read("context", CONTEXT), read("paths", WIDE)
    )
    scores, fits = forecasts(frame)
    (root / "fits.json").write_text(json.dumps(fits, allow_nan=False, separators=(",", ":")) + "\n")
    scores.to_csv(root / "learn.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    for arm in ("early", "wide"):
        print(
            arm,
            len(scores),
            {name: int(scores[f"{arm}_{name}_side"].ne(0).sum()) for name in DESIGNS},
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model16"))
    parser.add_argument("--previous", type=Path, default=Path("artifacts/model15"))
    args = parser.parse_args()
    run(args.root, args.previous)
