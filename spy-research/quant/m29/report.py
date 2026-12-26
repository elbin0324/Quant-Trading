"""Build a standalone local HTML report and flat trade exports from derived evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

VIEWS = ("primary", "combined", "below_two", "three", "combined_three")
LABELS = {
    "primary": "Repeat signal",
    "combined": "With failed breaks",
    "below_two": "Repeat · 1.8×",
    "three": "Repeat · 3×",
    "combined_three": "With failed breaks · 3×",
    "three_wide": "3× with 3% planned risk",
    "three_wide_no25": "3× · 3% risk · $2K floor",
    "combined_18": "With failed breaks · 1.8×",
    "raw": "Omit futures adjustment",
    "unmasked": "Keep contract roll dates",
    "vix": "Add intraday VIX when fresh",
    "lag5": "Lag peers by 5 minutes",
    "now": "Skip confirmation",
    "smooth": "Average three scores",
    "two_reversals": "Two opposite readings",
    "hold": "Stop or session end",
    "timeout": "90-minute expiry",
    "trail": "Trailing stop",
    "thirds": "Three exits with trail",
    "full1": "Take all at 1R",
    "half1": "Take half at 1R",
    "auction": "Failed break alone",
    "sampled": "Irregular SPY marks",
    "matched_window": "Minute data from 2020 onward",
    "alt_full": "Alternative bars and signals",
    "alt_fills": "Alternative fills",
    "combined_alt": "Both signals on alternative bars",
    "combined_sampled": "Both on irregular marks",
    "combined_window": "Both on minutes from 2020",
    "combined_thirds": "Both with three exits",
    "combined_trail": "Both with trailing stop",
    "combined_half1": "Both with half at 1R",
}


def records(x):
    return json.loads(x.to_json(orient="records", double_precision=6))


def clock(m):
    m = int(m) + 570
    return f"{m // 60:02d}:{m % 60:02d}"


def trades(src, policy="primary"):
    base = src / policy / "normal"
    t = pd.read_csv(base / "trades.csv.gz")
    f = pd.read_csv(base / "fills.csv.gz")
    if len(f) != 2 * len(t):
        raise ValueError("expected one sale per entry")
    for i, name in [(0, "entry_fill"), (1, "exit_fill")]:
        t[name] = t.order_id.map(f.loc[f.leg == i].set_index("order_id").price)
    if t[["entry_fill", "exit_fill"]].isna().any().any():
        raise ValueError("missing fill")
    t["decision_et"] = (t.t + 1).map(clock)
    t["entry_et"] = t.entry_t.map(clock)
    t["exit_minute_et"] = t.exit_t.map(clock)
    cols = "date order_id decision_et entry_et exit_minute_et side qty entry_fill initial_stop exit_fill reason gross fees friction net equity reserve max_mark min_mark wicks over_risk".split()
    if policy == "primary":
        x = pd.read_csv(src / "rationale.csv.gz").iloc[t.order_id].reset_index(drop=True)
        for k in ["day", "date", "t", "side", "order_id"]:
            np.testing.assert_array_equal(t[k], x[k])
        names = "level reaction tests pivot width adjusted cost score_flow score_price score_context score_zones score_baseline peer_effect previous_5 previous_10 roll_masked".split()
        df = pd.concat([t[cols], x[names]], axis=1)
    else:
        x = pd.read_csv(src / "combined_proposals.csv.gz").iloc[t.order_id].reset_index(drop=True)
        for k in ["day", "t", "side"]:
            np.testing.assert_array_equal(t[k], x[k])
        df = pd.concat([t[cols], x[["kind", "failure", "forecast", "cost_est"]]], axis=1)
    df.to_csv(src / (policy + "_trades.csv"), index=False, float_format="%.10g")
    return df


def generate(root):
    payload = {"labels": LABELS, "views": list(VIEWS)}
    paths = pd.read_csv(root / "paths.csv.gz")
    market = pd.read_csv(root / "market.csv").set_index("period")
    for stage in ("recent", "history"):
        src = root / stage
        m = pd.read_csv(src / "summary.csv")
        yr = pd.read_csv(src / "years.csv")
        dy = pd.read_csv(src / "sessions.csv.gz")
        tables = {}
        for item in VIEWS:
            for case in ("normal", "stress"):
                key = item + "_" + case
                z = dy.loc[(dy.name == item) & (dy.scenario == case)]
                s = m.loc[(m.name == item) & (m.scenario == case)]
                a = yr.loc[(yr.name == item) & (yr.scenario == case)]
                assert len(s) == 1 and z.trades.sum() == a.n.sum() == s.trades.iloc[0]
                assert abs(z.net.sum() - s.net.iloc[0]) < 0.001
                assert abs(z.equity.iloc[-1] - 30000 - z.net.sum()) < 0.001
                tables[key] = dict(
                    summary=records(s)[0],
                    years=records(a),
                    equity=(z.equity * 100).round().astype(int).tolist(),
                    trades=z.trades.to_list(),
                )
        evidence = trades(src)
        trades(src, "combined")
        events = json.loads((src / "visits.json").read_text())
        bp = (
            paths.loc[paths.period == stage]
            .set_index("order_id")
            .bp.loc[evidence.order_id]
            .tolist()
        )
        assert len(events) == len(bp) == len(evidence)
        trials = []
        # Preserve locked outcomes, plus a conservative diagnostic for a
        # terminal balance that cannot pay two minimum $1 tickets.
        for family in ("primary", "combined"):
            folder = src / "resample"
            rows = pd.read_csv(folder / (family + "_resample.csv"))
            floor = m.loc[m.scenario.eq("normal")].set_index("name").capital_floor
            for j, r in rows.iterrows():
                profile = "fixed150" if r["name"] == family else r["name"].removeprefix("combined_")
                samples = pd.read_csv(folder / f"{family}_{profile}_{r.scenario}.csv.gz")
                assert len(samples) == 1000 and int(samples.halt.sum()) == r.halt
                short = (samples.end < floor[r["name"]] + 2 - 1e-7) & (samples.halt == 0)
                rows.loc[j, "terminal_short"] = int(short.sum())
                rows.loc[j, "halt_including_short"] = int(short.sum() + r.halt)
            trials.append(rows)
        pd.concat(trials, ignore_index=True).to_csv(src / "funding_review.csv", index=False)
        data = dict(
            tables=tables,
            days=z.date.astype(str).tolist(),
            events=events,
            prices=bp,
            ledger=records(evidence),
            passive=round(float(market.loc[stage, "net"]), 2),
            tests=records(
                m.loc[
                    m.name.isin(LABELS) & m.scenario.isin(["normal", "stress"]),
                    [
                        "name",
                        "scenario",
                        "net",
                        "trades",
                        "marked_dd",
                        "loss_minus_top5",
                        "median_hold",
                    ],
                ]
            ),
            sims=records(pd.concat(trials)) if trials else [],
        )
        payload[stage] = data
    template = Path(__file__).with_name("report.html").read_text()
    encoded = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    (root / "report.html").write_text(template.replace("__EVIDENCE__", encoded))


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
