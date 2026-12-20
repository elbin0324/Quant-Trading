"""Check the observed ES–MES spread persistence, optionally rebuilding private inputs."""

import argparse
import csv
import gzip
import json
from io import TextIOWrapper
from pathlib import Path

from quant.m18_persistence import blocks, study, unpack

HEADER = ["date", "start_s", "ticks"]


def differences(a):
    import numpy as np

    if a.ndim != 2 or a.shape[1] != 5 or not len(a):
        raise ValueError("Expected second, ES close/volume and MES close/volume")
    t, es, mes = a[:, 0], a[:, 1], a[:, 3]
    known = ~np.isnan(mes)
    prices = np.r_[es, mes[known]]
    if (
        not np.isfinite(t).all()
        or not (np.diff(t) > 0).all()
        or (t % 1).any()
        or not np.isfinite(prices).all()
        or (prices <= 0).any()
        or (prices * 4 % 1).any()
    ):
        raise ValueError("Expected ordered whole seconds and quarter-point closes")
    delta = (es - mes) * 4
    return {int(s): int(x) if ok else None for s, x, ok in zip(t, delta, known, strict=True)}


def rebuild(source, destination):
    import numpy as np

    files = sorted(source.glob("*.npy"))
    if not files:
        raise ValueError("No private one-second files")
    with (source / "coverage.csv").open(newline="") as f:
        audit = list(csv.DictReader(f))
    if [row["day"] for row in audit] != [f.stem for f in files]:
        raise ValueError("Incomplete calendar")
    rows = []
    for path, rec in zip(files, audit, strict=True):
        marks = differences(np.load(path, allow_pickle=False))
        expected = tuple(int(rec[k]) for k in ("first_end", "last_end", "es", "paired"))
        if (
            min(marks),
            max(marks),
            len(marks),
            sum(v is not None for v in marks.values()),
        ) != expected:
            raise ValueError("Mismatch against the one-second audit")
        rows.extend(blocks(path.stem, marks))
    with gzip.GzipFile(str(destination), "wb", mtime=0) as gz, TextIOWrapper(gz, newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)


def read(path):
    with gzip.open(path, "rt", newline="") as f:
        rows = csv.reader(f)
        if next(rows, None) != HEADER:
            raise ValueError("Wrong persistence file")
        return unpack(rows)


def run(root, source=None):
    root.mkdir(parents=True, exist_ok=True)
    path = root / "persistence.csv.gz"
    if source is not None:
        rebuild(source, path)
    report = study(read(path))
    (root / "persistence.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--rebuild", action="store_true", help="Derive differences from one-second files"
    )
    cli.add_argument("--source", type=Path, default=Path("data/m3_second"))
    cli.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    args = cli.parse_args()
    run(args.root, args.source if args.rebuild else None)
