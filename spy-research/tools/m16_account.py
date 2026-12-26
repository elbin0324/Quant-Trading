"""Reprice, reroute and audit the V16 account policies."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant import m15_account, m16_account


def read(root, name):
    return pd.read_csv(root / (name + ".csv.gz"), float_precision="round_trip")


def load(root, prev):
    prior = json.loads((prev / "accounts.json").read_text())
    days = prior["days"]
    panel = m15_account.inputs(read(prev, "timing"), read(prev, "learn"), days)
    paths = read(root, "paths")
    panel = m16_account.join(panel, paths.loc[paths.date.ge(days[0])])
    return m16_account.join(panel, read(root, "learn")), days


def save(root, report, orders):
    (root / "accounts.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    orders.to_csv(
        root / "portfolio.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
    for name, book in report["accounts"].items():
        print(
            name, [(r["n"], r["net"], r["recent"]["net"], r["unresolved"]) for r in book.values()]
        )


def run(root, prev):
    data, days = load(root, prev)
    report, log = m16_account.evaluate(data, days)
    old = read(prev, "portfolio").query("policy=='hit'").reset_index(drop=True)
    baseline = log.query("policy=='v15'").reset_index(drop=True)
    cols = old.columns.difference(["policy", "forecast"])
    pd.testing.assert_frame_equal(old[cols], baseline[cols], check_dtype=False, check_exact=True)
    save(root, report, log)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model16"))
    cli.add_argument("--previous", type=Path, default=Path("artifacts/model15"))
    args = cli.parse_args()
    run(args.root, args.previous)
