"""Package the V15 studies as one self-contained interactive research report."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path


def read_gz(path):
    with gzip.open(path, "rt", newline="") as f:
        yield from csv.DictReader(f)


def account_data(root):
    full = json.loads((root / "accounts.json").read_bytes())
    reduced = json.loads((root / "ablation.json").read_bytes())
    days = full["days"]
    indexes = {day: i for i, day in enumerate(days)}

    def keys(x):
        return (x["date"], x["s"], x["d"])

    labels = {keys(x): x["q_result"] for x in read_gz(root / "learn.csv.gz")}
    series = {
        model: {mode: [] for mode in ("normal", "stress")}
        for model in ("direct", "hit", "hit_cancel", "reduced")
    }
    for file in ("portfolio.csv.gz", "reduced-orders.csv.gz"):
        for order in read_gz(root / file):
            if order["reason"] == "unresolved":
                raise ValueError("Unresolved exit needs provisional display")
            if not order["net"]:
                continue
            series[order["policy"]][order["scenario"]].append(
                [
                    indexes[order["date"]],
                    round(100 * float(order["net"])),
                    int(order["side"]),
                    labels[keys(order)],
                    int(float(order["entry_s"])),
                    int(float(order["exit_s"])),
                    float(order["risk"]),
                    float(order["entry"]),
                    float(order["exit"]),
                ]
            )
    for name, modes in series.items():
        for mode, records in modes.items():
            summary = (
                full["accounts"][name][mode]
                if name != "reduced"
                else reduced["results"][mode]["all"]["reduced"]
            )
            if summary["n"] != len(records) or round(summary["net"] * 100) != sum(
                r[1] for r in records
            ):
                raise ArithmeticError("Report cash mismatch")
            hist = Counter(r[0] for r in records)
            if len(hist) != summary["active"] or any(
                a[0] > b[0] for a, b in zip(records, records[1:])
            ):
                raise ValueError("Check order dates")
    return dict(days=days, series=series, calls=json.loads((root / "calls.json").read_text()))


def render(root):
    data = account_data(root)
    template = (Path(__file__).resolve().parents[1] / "quant/m15_report.html").read_text()
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    page = template.replace("__REPORT_DATA__", raw)
    (root / "report.html").write_text(page)
    hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.iterdir())
        if p.is_file() and p.name != "sha256.json" and p.suffix in (".json", ".gz", ".html")
    }
    (root / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model15"))
    render(parser.parse_args().root)
