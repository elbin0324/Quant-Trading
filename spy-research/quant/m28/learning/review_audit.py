"""Duration and single-review diagnostics for the 2015–21 development segment."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ..execution import Config, matched, simulate
from . import apply, fit_predict, review
from .audit import END, START, load, stats


def compare(data, panel, orders, out):
    timing = []
    evaluations = []
    scenarios = [
        Config(position_risk=r, daily_risk=day, delay=d, slip=s)
        for r, day in ((75.0, 225.0), (150.0, 300.0))
        for d, s in ((2, 0.01), (3, 0.02))
    ]
    for cfg in scenarios:
        reference = simulate(data, orders, config=cfg)
        for duration in (60, 85, 90, 95, 120, 180, 390):
            res = simulate(data, orders.assign(hold=duration), config=cfg)
            label = f"deadline{duration}_delay{cfg.delay}_risk{cfg.position_risk:g}"
            comp = matched(data, reference.trades.assign(hold=duration), cfg).paths
            delta = comp.net.sum() - reference.trades.net.sum()
            hold = res.trades.exit_t - res.trades.entry_t
            timing.append(
                stats(res, label)
                | {
                    "duration": hold.mean(),
                    "median": hold.median(),
                    "max_hold": hold.max(),
                    "matched_delta": delta,
                }
            )
    pd.DataFrame(timing).to_csv(out / "timing.csv", index=False, float_format="%.6f")
    for after in (45, 90):
        train = review.states(data, panel, after=after)
        models = review.fit_reviews(panel, train, first=START, last=END)
        for cfg in scenarios:
            base = simulate(data, orders, config=cfg)
            rs = (
                train
                if cfg.delay == 2
                else review.states(data, panel, labels=False, delay=cfg.delay, after=after)
            )
            values = review.decisions(panel, rs, models)
            if cfg.delay == 2 and cfg.position_risk == 75.0:
                f = values[rs.day, rs.index, (1 - rs.side) // 2] / panel.risk[rs.day, rs.index]
                ok = np.isfinite(f) & np.isfinite(rs.y)
                print(
                    after,
                    "minute review",
                    ok.sum(),
                    "IC",
                    np.corrcoef(f[ok], rs.y[ok])[1, 0],
                    "forecast SD",
                    f[ok].std(),
                    "realized SD",
                    rs.y[ok].std(),
                )
            for buffered in (False, True) if after == 45 else (False,):
                proposed = review.amend(panel, orders, values, after=after, buffered=buffered)
                res = simulate(data, proposed, config=cfg)
                pos = base.trades.copy()
                for key in ("review_exit", "review_after", "hold"):
                    pos[key] = proposed[key].to_numpy()[pos.order_id]
                paired = matched(data, pos, cfg).paths
                diff = paired.net.to_numpy() - pos.net.to_numpy()
                label = f"review{after}_{buffered}_{cfg.delay}_risk{cfg.position_risk:g}"
                hold = res.trades.exit_t - res.trades.entry_t
                evaluations.append(
                    stats(res, label)
                    | {
                        "matched_delta": diff.sum(),
                        "matched_exits": np.sum(paired.reason == "review"),
                        "matched_held": np.sum(paired.review_event == 0),
                        "review_exits": np.sum(res.trades.reason == "review"),
                        "review_held": np.sum(res.trades.review_event == 0),
                        "duration": hold.mean(),
                        "median": hold.median(),
                        "max_hold": hold.max(),
                    }
                )
    report = pd.DataFrame(evaluations)
    report.to_csv(out / "review.csv", index=False, float_format="%.6f")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "context", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    data, panel = load(args.data, args.context)
    predictions, _ = fit_predict(panel, start=START, end=END)
    orders, _ = apply(panel, predictions, management="fixed", calibrated=False)
    print(compare(data, panel, orders, args.out).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
