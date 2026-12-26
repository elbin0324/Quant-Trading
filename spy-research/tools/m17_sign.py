"""Verify and score day-level ETF sign controls for V17."""

import argparse
import json
from pathlib import Path

from quant.m17_sign import reference
from tools.m17_stats import load


def run(root):
    report, ledger = reference(load(root))
    stats = json.loads((root / "stats.json").read_text())
    for period in ("all", "recent"):
        base = stats[period]["cash"]["normal"]
        checks = dict(
            direction_mse_delta=base["mse"]["breadth_vs_es_direction"],
            net_delta=base["comparison"]["breadth_vs_es"]["delta"],
            approved=base["approvals"]["breadth"]["n"],
        )
        for name, value in checks.items():
            if abs(report[period][name]["observed"] - value) > 1e-10:
                raise ArithmeticError(f"Disagreement with original {period} {name}")
    ledger.to_csv(
        root / "sign-refits.csv.gz", index=False, compression=dict(method="gzip", mtime=0)
    )
    (root / "sign.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    run(parser.parse_args().root)
