"""Replay and publish all approved first-contact orders."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m15_account import evaluate, inputs


def run(root, previous):
    days = json.loads((previous / "summary.json").read_text())["days"]
    paths, predictions = (
        pd.read_csv(root / (k + ".csv.gz"), float_precision="round_trip")
        for k in ("timing", "learn")
    )
    report, log = evaluate(inputs(paths, predictions, days), days)
    report["days"] = days
    (root / "accounts.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    log.to_csv(root / "portfolio.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    for label, scenarios in report["accounts"].items():
        for key, r in scenarios.items():
            print(
                label,
                key,
                r["routing"],
                r["n"],
                r["active"],
                r["gross"],
                r["net"],
                r["ci"],
                r["recent"]["net"],
                r["in_transit"],
                r["beyond_reserve"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model15"))
    parser.add_argument("--previous", type=Path, default=Path("artifacts/model14"))
    args = parser.parse_args()
    run(args.root, args.previous)
