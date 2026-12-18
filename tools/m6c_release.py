"""Build the portable Model 6C examples and self-contained frequency report."""

import json
from pathlib import Path

import pandas as pd

from quant.m5_panel import dump
from quant.m6_study import get
from quant.m6c_engine import boundaries
from quant.m6c_score import score
from tools.m6c_fit import OUT, STORE, training_rows
from tools.m6c_run import seal


def examples():
    ledger = pd.read_csv(OUT / "ledger.csv.gz", float_precision="round_trip")
    history = pd.read_csv(OUT / "calibration.csv.gz", float_precision="round_trip")
    offers = pd.read_csv(OUT / "offers.csv.gz", float_precision="round_trip")
    for y in (2025, 2026):
        year = str(y)
        # Fixed selection by time. Do not select an example by its realized profit.
        t = ledger[(ledger.scenario == "normal") & ledger.date.str.startswith(year)].iloc[0]
        f = get(OUT / "fits" / f"{y}.json")
        inputs = training_rows(y)
        ix = inputs[(inputs.date == t.date) & (inputs.s == t.s) & (inputs.plan == t.plan)]
        if len(ix) != 1:
            raise ValueError("Ambiguous example")
        candidate = ix.iloc[0]
        sample = pd.concat([history[history.year == y], offers[offers.date.str.startswith(year)]])
        peaks = (
            sample[(sample.date < t.date) & (boundaries(sample.trigger) == t.window)]
            .groupby("date")
            .score.max()
            .tail(63)
        )
        record = dict(
            date=t.date,
            plan=t.plan,
            s=int(t.s),
            trigger=int(t.trigger_s),
            window=int(t.window),
            pts=float(t.pts),
            earlier_peaks=peaks.to_dict(),
            features={k: float(candidate[k]) for k in f["features"]},
            reference=dict(score=t.score, threshold=t.threshold),
        )
        out = score(f, record)
        if not out["exceeds_threshold"]:
            raise ValueError("Expected qualifying example")
        dump(OUT / f"example-{y}.json", record)


def render():
    text = Path("quant/m6c_report.html").read_text()
    if text.count("__PACE_JSON__") != 1:
        raise ValueError("Missing report insertion point")
    payload = get(STORE / "dashboard.json")
    stats = get(OUT / "summary.json")
    if stats["days"] != payload["days"]:
        raise ValueError("Date list mismatch")
    for k, run in payload["runs"].items():
        reports = [stage[k] for stage in stats["stages"].values()]
        if (
            len(run) != sum(r["n"] for r in reports)
            or abs(sum(t["net"] for t in run) - sum(r["net"] for r in reports)) > 0.001
        ):
            raise ValueError("Ledger totals mismatch")
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    (OUT / "report.html").write_text(text.replace("__PACE_JSON__", data))
    seal()


if __name__ == "__main__":
    examples()
    render()
