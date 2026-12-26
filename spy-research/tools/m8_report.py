"""Render a standalone, private research dashboard from Model 8 aggregate and order files."""

import csv
import gzip
import json
from pathlib import Path

from quant.m4_freeze import digest

BASE = Path("artifacts/model8")
TEMPLATE = Path("quant/m8_report.html")
LABEL = {
    "2021": "development",
    "2022": "development",
    "2023": "development",
    "2024": "validation",
    "2025": "final",
    "2026": "final",
}
SCENARIOS = ("normal", "both")
NUMERIC = (
    "side d lo hi price trigger_mark entry_s entry exit_s exit stop target pts net balance "
    "forecast q threshold"
).split()


def payload(path=BASE):
    def data(stem):
        return json.loads((path / (stem + ".json")).read_text())

    summary = data("summary")
    risk = data("current-risk")["periods"]
    targets = data("targets")["periods"]
    loss = data("current-losses")
    veto = data("veto")
    clock = data("clock")
    context = iter(data("inspect"))
    group = {}
    for period, accounts in summary["periods"].items():
        group[period] = dict(ordinary=loss[period], sim={})
        for scenario in SCENARIOS:
            group[period]["sim"][scenario] = dict(
                stats={k: v[scenario] for k, v in accounts.items() if scenario in v},
                risk={k: v[scenario] for k, v in risk[period]["reaction"].items()},
                timing=clock[period][scenario],
                targets={k: v[scenario] for k, v in targets[period]["reaction"].items()},
                filters={k: v[scenario] for k, v in veto[period].items()},
                trades=[],
            )
    with gzip.open(path / "ledger.csv.gz", "rt", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["policy"] != "reaction" or r["scenario"] not in SCENARIOS:
                continue
            b = next(context)
            if (r["date"], int(r["s"]), int(r["trigger"]), r["plan"], r["scenario"]) != (
                b["day"],
                b["contact"],
                b["decision"],
                b["plan"],
                b["scenario"],
            ):
                raise ValueError("Trade context mismatch")
            b.update(level=r["level"], reason=r["reason"], quality=r["quality"])
            b.update({k: round(float(r[k]), 6) for k in NUMERIC})
            group[LABEL[r["date"][:4]]]["sim"][r["scenario"]]["trades"].append(b)
    if next(context, None) is not None:
        raise ValueError("Unused context")
    for part in group.values():
        for sim in part["sim"].values():
            stats = sim["stats"]["reaction"]
            trades = sim["trades"]
            cash = 3000000
            for row in trades:
                cash += round(100 * row["net"])
                if cash != round(row["balance"] * 100):
                    raise ValueError("Running cash mismatch")
            if len(trades) != stats["n"] or cash != round(100 * stats["ending"]):
                raise ValueError("Trade count or equity mismatch")
            for v in ("risk", "targets", "filters"):
                if any(sim[v]["base"][k] != stats[k] for k in ("n", "net", "drawdown", "coverage")):
                    raise ValueError("Account mismatch")
    return group


def render(data):
    template = TEMPLATE.read_text()
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    if template.count("__M8_JSON__") != 1:
        raise ValueError("Template")
    return template.replace("__M8_JSON__", raw)


def build(path=BASE):
    (path / "report.html").write_text(render(payload(path)))
    hashes = {
        str(p.relative_to(path)): digest(p)
        for p in sorted(path.rglob("*"))
        if p.is_file() and p.name != "sha256.json"
    }
    (path / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")


if __name__ == "__main__":
    build()
