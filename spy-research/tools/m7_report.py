"""Create a self-contained review with no external scripts, requests or API keys."""

import json
from pathlib import Path

import pandas as pd

from quant.m4_account import fills
from quant.m4_freeze import digest
from quant.m5_panel import dump
from quant.m6_account import SCENARIOS
from quant.m6_study import get
from tools.m7_panel import OUT, ROOT
from tools.m7_study import check


def build():
    winner = check()
    report = get(OUT / "summary.json")
    if winner != report["winner"]:
        raise ValueError("Unverified choice")
    table = fills(pd.read_csv(OUT / "ledger.csv.gz", float_precision="round_trip"))
    table = table[table.policy == winner]
    runs = {}
    for key in SCENARIOS:
        orders = table[table.scenario == key].sort_values(["date", "trigger"])
        n = sum(stage[winner][key]["n"] for stage in report["periods"].values())
        if len(orders) != n:
            raise ValueError("Inconsistent ledger")
        runs[key] = json.loads(orders.to_json(orient="records", double_precision=15))
    other = fills(pd.read_csv(OUT / "exit-ledger.csv.gz"))
    active = other[(other.policy == "adaptive_refit") & (other.date >= "2025")]
    daily = active.pivot_table(
        index="date", columns="scenario", values="net", aggfunc="sum", fill_value=0
    )
    best = daily.nlargest(2, "normal")
    report["concentration"] = dict(
        dates=best.index.tolist(), remaining=daily.drop(best.index).sum().round(2).to_dict()
    )
    dump(
        ROOT / "dashboard.json",
        {**report, "runs": runs, "alternatives": get(OUT / "alternatives.json")},
    )
    template = Path("quant/m7_report.html").read_text(encoding="utf-8")
    if template.count("__M7_JSON__") != 1:
        raise ValueError("Expected one report placeholder")
    payload = (ROOT / "dashboard.json").read_text(encoding="utf-8").replace("<", r"\u003c")
    (OUT / "report.html").write_text(template.replace("__M7_JSON__", payload), encoding="utf-8")


def seal():
    files = {
        str(p.relative_to(OUT)): digest(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p.name != "sha256.json" and p.suffix in (".html", ".gz", ".json")
    }
    dump(OUT / "sha256.json", files)


if __name__ == "__main__":
    build()
    seal()
