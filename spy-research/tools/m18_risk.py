"""Audit adverse ES moves and paired whole-day returns on V18 unprotected holds."""

import argparse
import csv
import gzip
import json
from itertools import groupby
from pathlib import Path

from quant import m18_hold, m18_risk
from tools.m18_basis import ticks


def run(root, data=None):
    days = json.loads((root / "hold.json").read_text())["days"]
    with gzip.open(root / "hold.csv.gz", "rt", newline="") as f:
        holds = [m18_hold.decode(r) for r in csv.DictReader(f)]
    path = root / "risk.csv"
    if data is not None:
        risks = []
        for date, rows in groupby(holds, key=lambda r: r["date"]):
            tape = ticks(data / f"{date}.npy")
            risks.extend(m18_risk.measure(r, tape) for r in rows)
    else:
        with path.open(newline="") as f:
            rows = csv.DictReader(f)
            if rows.fieldnames != list(m18_risk.FIELDS):
                raise ValueError("Unexpected risk record fields")
            risks = [{k: v if k == "date" else int(v) for k, v in row.items()} for row in rows]
    report = m18_risk.study(days, holds, risks)
    if data is not None:
        with path.open("w", newline="") as f:
            out = csv.DictWriter(f, fieldnames=m18_risk.FIELDS, lineterminator="\n")
            out.writeheader()
            out.writerows(risks)
    (root / "risk.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    cli.add_argument("--data", type=Path, default=Path("data/m3_second"))
    cli.add_argument("--rebuild", action="store_true")
    args = cli.parse_args()
    run(args.root, args.data if args.rebuild else None)
