"""Build an offline report and seal the local Model 9 release."""

import csv
import gzip
import json
from pathlib import Path

from quant.m4_freeze import digest

OUT = Path("artifacts/model9")
TEMPLATE = Path(__file__).resolve().parents[1] / "quant/m9_report.html"
GATES = ("all", "prior", "refit")


def trade(row):
    def number(name):
        return int(float(row[name]))

    def cents(name):
        return round(100 * float(row[name]))

    def leg(clock, role):
        return [number(clock), row[role + "_reason"], cents(role + "_net")]

    legs = [leg("first_s", "first")]
    if row.get("second_s"):
        legs.append(leg("second_s", "second"))
    legs.append(leg("exit_s", "last"))
    if sum(a[2] for a in legs) != cents("net"):
        raise ValueError("Position net")
    return [
        row["date"],
        row["plan"],
        number("side"),
        number("entry_s"),
        float(row["entry"]),
        float(row["pts"]),
        cents("net"),
        legs,
        row.get("early_choice", "") or row.get("early", ""),
        row["touch_choice"],
        row["fill_choice"],
        number("idx"),
    ]


def enrich(folder, source, periods):
    triple = source == "ladder"
    with gzip.open(folder / f"{source}.csv.gz", "rt") as f:
        for r in csv.DictReader(f):
            mask = int(r["selected"])
            if mask == 0 or r["reason"] in ("unresolved", "cancel"):
                continue
            root = periods[r["stage"]][r["scenario"]]
            for bit, k in enumerate(GATES if triple else [""]):
                if mask & (1 << bit):
                    record = (root[k] if k else root)[r["policy"]]
                    record.setdefault("rows", []).append(trade(r))
    for stage in periods.values():
        for setting in stage.values():
            for batch in setting.values() if triple else [setting]:
                for a in batch.values():
                    rows = a.setdefault("rows", [])
                    if len(rows) != a["n"] or sum(r[6] for r in rows) != round(a["net"] * 100):
                        raise ValueError("Incomplete report ledger")
                    a["without_two"] = round(
                        (
                            sum(r[6] for r in rows)
                            - sum(sorted((r[6] for r in rows), reverse=True)[:2])
                        )
                        / 100,
                        2,
                    )


def build(folder):
    def read(kind):
        return json.loads((folder / (kind + ".json")).read_text())

    data = {
        k: read(k)["periods"]
        for k in ("ladder", "dynamic", "integrated", "defense", "quantity", "open")
    }
    for kind in ("ladder", "dynamic", "integrated"):
        enrich(folder, kind, data[kind])
    data["trace"] = read("trace")
    data["protect"] = read("protect")["periods"]
    full = read("continuous")
    for scenario, accounts in full.items():
        for mode, record in accounts.items():
            record["rows"] = [
                r
                for stage in ("development", "validation", "final")
                for r in data["ladder"][stage][scenario]["refit"][mode]["rows"]
            ]
            record["without_two"] = record["without_best_two_trades"]
            if (
                sum(r[6] for r in record["rows"]) != round(record["net"] * 100)
                or len(record["rows"]) != record["n"]
            ):
                raise ValueError("Continuous history")
    data["ladder"]["whole"] = {k: {"refit": v} for k, v in full.items()}
    data["dates"] = read("summary")["days"]
    data["screens"] = read("open")["screen_counts"]
    data["original"] = read("summary")["periods"]
    data["direct"] = read("b-summary")["periods"]
    text = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = TEMPLATE.read_text()
    if template.count("__DATA__") != 1:
        raise ValueError("Template")
    (folder / "report.html").write_text(template.replace("__DATA__", text))
    hashes = {
        p.relative_to(folder).as_posix(): digest(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.name != "sha256.json"
    }
    (folder / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")


if __name__ == "__main__":
    build(OUT)
