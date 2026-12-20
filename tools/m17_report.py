"""Build one standalone report from both studies, verifying the displayed arrays."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path


def read(path):
    with gzip.open(path, "rt", newline="") as handle:
        yield from csv.DictReader(handle)


def key(row):
    return row["date"], row["s"], row.get("d")


def descriptors(root, version, orders):
    wanted = {key(r) for r in orders}

    def keep(name):
        return {key(r): r for r in read(root / name) if key(r) in wanted}

    if version == 16:
        prior = root.parent / "model15"
        marks = {
            key(r): r
            for r in read(prior / "timing.csv.gz")
            if r["stage"] == "1" and key(r) in wanted
        }
        scores = keep("learn.csv.gz")
        return {
            k: [
                float(r["level"]),
                float(r["visit"]),
                round(float(scores[k]["geometry_reject"]), 4),
                round(float(scores[k]["full_reject"]), 4),
            ]
            for k, r in marks.items()
        }
    marks = keep("clock.csv.gz")
    context = keep("breadth.csv.gz")
    out = {}
    for k, r in marks.items():
        state = next(
            (
                label
                for col, label in (
                    ("es_hold", "Held outside"),
                    ("es_retest", "Retest held"),
                    ("es_fail", "Failed break"),
                )
                if float(r[col]) != 0
            ),
            "No break",
        )
        out[k] = [
            state,
            float(r["pts"]),
            int(context[k]["c_ok"]) if k in context else None,
            round(float(r["es_return"]), 3),
        ]
    return out


def database(home):
    out = {"policies": {}}
    for version in (16, 17):
        root = home / f"model{version}"
        results = json.loads((root / "accounts.json").read_text())
        if out.setdefault("days", results["days"]) != results["days"]:
            raise ValueError("Different session sets")
        indexes = {d: i for i, d in enumerate(out["days"])}
        orders = list(read(root / "portfolio.csv.gz"))
        detail = descriptors(root, version, orders)
        for name, book in results["accounts"].items():
            display = out["policies"][name] = {"version": version}
            for case, result in book.items():
                if result["unresolved"]:
                    raise ValueError("Cannot present a complete account with unknown prices")
                trades = []
                for r in orders:
                    if r["policy"] != name or r["scenario"] != case or not r["net"]:
                        continue
                    trades.append(
                        [
                            indexes[r["date"]],
                            round(100 * float(r["net"])),
                            int(r["side"]),
                            r["reason"],
                            int(float(r["entry_s"])),
                            int(float(r["exit_s"])),
                            float(r["risk"]),
                            float(r["entry"]),
                            float(r["exit"]),
                            round(float(r["forecast"]), 4),
                            int(r["s"]),
                            detail[key(r)],
                        ]
                    )
                if len(trades) != result["n"] or sum(r[1] for r in trades) != round(
                    100 * result["net"]
                ):
                    raise ArithmeticError("Dashboard settlements disagree")
                display[case] = dict(
                    trades=trades,
                    ci=result["ci"],
                    recent_ci=result["recent"]["ci"],
                    approvals=result["approval_count"],
                )
    return out


def manifest(root):
    hashes = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(root.iterdir())
        if f.is_file() and f.name != "sha256.json" and f.suffix in (".json", ".gz", ".html", ".csv")
    }
    (root / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")


def render(home):
    template = Path(__file__).resolve().parents[1] / "quant/m17_report.html"
    encoded = json.dumps(database(home), allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    report = template.read_text().replace("__REPORT_DATA__", encoded)
    (home / "model17" / "report.html").write_text(report)
    for model in ("model16", "model17"):
        manifest(home / model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    render(parser.parse_args().artifacts)
