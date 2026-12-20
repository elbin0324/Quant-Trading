"""Compare each real posted level to its own same-side opening print."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m18_attribution import evaluate


def run(root):
    x = pd.read_csv(root / "passive.csv.gz", float_precision="round_trip")
    if (
        x.date.nunique() != 259
        or len(x) != 259 * 11
        or not x.s.isin(range(59400, 77401, 1800)).all()
    ):
        raise ValueError("Expected the full dated MES decision grid")
    report = evaluate(x)
    (root / "attribution.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    print(report["coverage"])
    for activation, cases in report["results"].items():
        print(activation, cases["primary"]["lower"], cases["primary"]["upper"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    run(cli.parse_args().root)
