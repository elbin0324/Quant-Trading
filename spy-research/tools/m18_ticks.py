"""Rebuild private ES seconds and export source-level V18 data quality counts."""

import argparse
import json
from pathlib import Path

from quant.m18_ticks import build

OUTPUT = Path("artifacts/model18/ticks.json")


def run(folder):
    report = build(folder)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    for name, q in report.items():
        print(name, {k: v for k, v in q.items() if k != "days"})
        print({d: row["usable"] for d, row in q["days"].items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "folder", type=Path, help="Private directory containing the pinned TBBO and ES.zip files"
    )
    run(cli.parse_args().folder)
