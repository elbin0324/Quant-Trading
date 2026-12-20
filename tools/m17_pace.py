"""Replay a prior-year participation benchmark on the original V17 breadth forecasts."""

import argparse
import json
from pathlib import Path

from quant.m2_sim import sessions
from quant.m17_account import join
from quant.m17_pace import evaluate
from tools.m16_account import read


def run(root):
    clock, paths, learned = (read(root, k) for k in ("clock", "paths", "learn"))
    days = [day for day in sessions() if day >= "2021"]
    panel = join(clock.loc[clock.date.ge(days[0])], paths.loc[paths.date.ge(days[0])], learned)
    report, ledger = evaluate(panel, days)
    (root / "pace.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    ledger.to_csv(root / "pace.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    print(report["cutoffs"])
    print(report["differences"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    run(cli.parse_args().root)
