"""Fit and export the V17 fixed-clock estimates."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m17_learn import BREADTH, CLOCK, DESIGNS, ID, OUTCOMES, forecasts


def run(root):
    def read(name, fields):
        return pd.read_csv(root / f"{name}.csv.gz", usecols=fields, float_precision="round_trip")

    result, fits = forecasts(
        read("clock", CLOCK), read("breadth", BREADTH), read("paths", ID + OUTCOMES)
    )
    (root / "fits.json").write_text(json.dumps(fits, allow_nan=False, indent=2) + "\n")
    result.to_csv(root / "learn.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    print(len(result), {name: int(result[name + "_side"].ne(0).sum()) for name in DESIGNS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    run(parser.parse_args().root)
