"""Build the V18 MES queue evidence from the pinned dated archive, or read its public export."""

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from quant import m18_passive as p

ROOT = Path("artifacts/model18")
ZIP_HASH = "ca8a16154450fbfc420dd4e0fe768869529a3fd3bbf7cb66af5ba34a965f2464"


def run(root=ROOT, dated=None):
    out = root / "passive.csv.gz"
    if dated is not None:
        if hashlib.sha256(dated.read_bytes()).hexdigest() != ZIP_HASH:
            raise ValueError("Expected pinned Novak dated MES ZIP")
        frame = p.panel(pd.read_csv(dated))
        root.mkdir(parents=True, exist_ok=True)
        frame.to_csv(out, index=False, compression={"method": "gzip", "mtime": 0})
    frame = pd.read_csv(out)
    if (
        list(frame) != p.COLUMNS
        or len(frame) != 259 * len(p.GRID)
        or frame.duplicated(["date", "s"]).any()
        or not frame.s.isin(p.GRID).all()
        or frame.date.nunique() != 259
        or frame.date.min() != "2023-11-21"
        or frame.date.max() != "2024-11-20"
    ):
        raise ValueError("Unexpected dated clock panel")
    report = dict(source_sha256=ZIP_HASH, **p.study(frame))
    (root / "passive.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(report["coverage"], report["market"])
    for mode, cases in report["scenarios"].items():
        print(mode, cases["2.47"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dated", type=Path, help="Rebuild the panel from the pinned private ZIP")
    args = parser.parse_args()
    run(args.root, args.dated)
