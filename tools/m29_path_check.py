"""Audit 42 selected V29 path records by remapping actual days into chronological
slots for the separate Python ledger. Signals are fixed at their original values.
Run from the project with PYTHONPATH=. and the prepared data folder in PREP.
"""

from dataclasses import replace
from os import environ
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m28.independent.ledger import grid_prices, replay, risk_grid, tape
from quant.m28.independent.v29_ledger import CASES, read_orders

root = Path("artifacts/model29")
data = tape(Path(environ["PREP"]) / "all.npz", 2026)
prices = grid_prices(data)
times, ready, risk = risk_grid(data)
out = []
for period in ["recent", "history"]:
    folder = root / period
    vote = pd.read_csv(folder / "changes.csv.gz")
    v = np.zeros_like(data["valid"], dtype=np.int8)
    v[vote.day, vote.t] = vote.side
    srcdays = pd.read_csv(folder / "primary/normal/daily.csv").day.to_numpy()
    month = data["dates"][srcdays] // 100
    unique = np.unique(month)
    lookup = [srcdays[month == m] for m in unique]
    assert len(unique) % 3 == 0
    starts = np.random.default_rng(2908).integers(len(unique), size=(1000, len(unique) // 3))
    for which in ["primary", "combined"]:
        orders = read_orders(folder, data, which == "combined", times, risk, ready)
        for policy in (
            ["primary", "below_two", "three", "three_wide_no25"]
            if which == "primary"
            else ["combined", "combined_three"]
        ):
            for case in ["normal", "stress"]:
                cfg = (
                    CASES[policy]
                    if policy != "three_wide_no25"
                    else replace(CASES["three_wide"], floor=200_000)
                )
                if case == "stress":
                    cfg = replace(cfg, delay=3, slip=2)
                file = (
                    which
                    + "_"
                    + ("fixed150" if policy == which else policy.replace("combined_", ""))
                    + "_"
                    + case
                    + ".csv.gz"
                )
                recorded = pd.read_csv(folder / "resample" / file)
                for i in sorted(
                    set(
                        [0]
                        + (
                            [int(recorded.halt.idxmax())]
                            if recorded.halt.max()
                            else [int(recorded.end.idxmin())]
                        )
                    )
                ):
                    days = np.concatenate(
                        [lookup[(x + y) % len(lookup)] for x in starts[i] for y in range(3)]
                    )
                    newdata = {k: data[k][days] for k in ("bars", "dates", "valid")}
                    controls = {"exit_long": v[days] < 0, "exit_short": v[days] > 0}
                    neworders = (
                        pd.DataFrame({"day": days, "index": np.arange(len(days))})
                        .merge(orders, on="day")
                        .drop(columns="day")
                        .rename(columns={"index": "day"})
                        .sort_values(["day", "t"])
                        .reset_index(drop=True)
                    )
                    b = replay(newdata, prices[days], neworders, cfg, 2018, controls)
                    d = b["daily"].iloc[-1]
                    t = b["trades"]
                    decisions = b["decisions"]
                    last = int(decisions.index[decisions.status == "filled"][-1])
                    stall = (
                        decisions.status.iloc[last + 1 :] == "unfunded"
                    ).any() and d.equity < cfg.floor / 100 + 10
                    low = (t.cash_before + t.min_mark).min()
                    end, dd, count = d.equity, d.marked_drawdown, len(t)
                    halt = bool(
                        stall or t.floor_hit.any() or (cfg.maintenance and t.margin_hit.any())
                    )
                    result = [
                        end,
                        dd,
                        count,
                        halt,
                        low < 15_000,
                        t.equity.max() >= 1_000_000,
                        low < 25_000,
                    ]
                    diff = np.asarray(result).astype(float) - recorded.iloc[i][
                        ["end", "dd", "count", "halt", "half", "million", "below25"]
                    ].to_numpy(float)
                    print(
                        period,
                        policy,
                        case,
                        i,
                        end,
                        dd,
                        count,
                        halt,
                        "diff",
                        np.max(np.abs(diff)),
                        flush=True,
                    )
                    out.append(
                        [
                            period,
                            policy,
                            case,
                            i,
                            end,
                            dd,
                            count,
                            halt,
                            np.max(np.abs(diff)),
                        ]
                    )
                    assert np.max(np.abs(diff)) < 0.0001
computed = pd.DataFrame(
    out,
    columns=[
        "period",
        "policy",
        "scenario",
        "draw",
        "ending_equity",
        "marked_dd",
        "count",
        "halt",
        "max_diff",
    ],
)
pd.testing.assert_frame_equal(
    computed, pd.read_csv(root / "independent" / "check.csv"), rtol=0, atol=1e-8
)
print(f"Verified {len(computed)} selected paths from the original block draws.")
