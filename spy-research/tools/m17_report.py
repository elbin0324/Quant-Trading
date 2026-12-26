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


def explanation(r, timing, paths):
    """The settlement tag can describe a clock scheduled by a prior price trigger."""
    delay, tag = (6, "n") if r["scenario"] == "normal" else (12, "z")
    path = r.get("path", "clock")
    horizon = {"early": 600, "wide": 1800, "bridge": 1800, "clock": 1790}[path]
    cutoff = int(r["s"]) + horizon
    side = int(r["side"])
    if path == "early":
        point = timing[key(r)]
        stamp = point["trigger"]
    elif path == "clock":
        direction = "long" if side == 1 else "short"
        stamp = paths[key(r)][f"{tag}_{direction}_trigger"]
    else:
        action = "follow" if side == int(r["d"]) else "fade"
        stamp = paths[key(r)][f"{path}_{tag}_{action}_trigger"]
    fired = int(float(stamp)) if stamp else None
    due = min(fired + delay, cutoff) if fired is not None else cutoff
    cause = r["reason"]
    if cause == "time":
        cause = "deadline"
        if path == "early" and due < cutoff:
            cause = "target" if side == int(float(point["rule"])) else "stop"
    return cause, fired, due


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
        wanted = {key(r) for r in orders if r["net"]}
        paths = {key(r): r for r in read(root / "paths.csv.gz") if key(r) in wanted}
        timing = (
            {
                key(r): r
                for r in read(home / "model15/timing.csv.gz")
                if r["stage"] == "1" and key(r) in wanted
            }
            if version == 16
            else {}
        )
        for name, book in results["accounts"].items():
            display = out["policies"][name] = {"version": version}
            for case, result in book.items():
                if result["unresolved"]:
                    raise ValueError("Cannot present a complete account with unknown prices")
                trades = []
                for r in orders:
                    if r["policy"] != name or r["scenario"] != case or not r["net"]:
                        continue
                    cause, fired, due = explanation(r, timing, paths)
                    trades.append(
                        [
                            indexes[r["date"]],
                            round(100 * float(r["net"])),
                            int(r["side"]),
                            cause,
                            int(float(r["entry_s"])),
                            int(float(r["exit_s"])),
                            float(r["risk"]),
                            float(r["entry"]),
                            float(r["exit"]),
                            round(float(r["forecast"]), 4),
                            int(r["s"]),
                            detail[key(r)],
                            r["reason"],
                            fired,
                            due,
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
