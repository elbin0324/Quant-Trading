"""Explain the secondary account's risk estimate and realized losses in dollars."""

import argparse
import json
from pathlib import Path

import pandas as pd


def attribution(ledger, forecasts, visits):
    keys = ["date", "s", "d"]
    rows = ledger.loc[ledger.policy.eq("hit") & ledger.net.notna()].copy()
    for source, cols in (
        (forecasts, ["b", "q_result"]),
        (visits.loc[visits.stage.eq(1)], ["visit", "level", "mark", "trigger"]),
    ):
        rows = rows.merge(source[keys + cols], on=keys, how="left", validate="many_to_one")
    if not rows.side.eq(rows.d).all() or rows.q_result.isna().any():
        raise ValueError("Expected complete labels and continuation trades")
    rows["over"] = rows.net.lt(-rows.risk)
    rows["loss"] = rows.net.lt(0)
    # Positive contributions are dollars worse than the estimated loss.
    adverse = rows.level - rows.d * rows.b
    rows["entry_move"] = 5 * rows.d * (rows.entry - rows.visit)
    rows["through_barrier"] = 5 * rows.d * (adverse - rows.mark)
    rows["exit_move"] = 5 * rows.d * (rows.mark - rows.exit)
    rows["excess"] = (-rows.net - rows.risk).round(2)
    sums = ["entry_move", "through_barrier", "exit_move"]
    rejects = rows.loc[rows.q_result.eq("reject")]
    if (
        not rejects[sums].sum(axis=1, min_count=3).eq(rejects.excess).all()
        or (rejects.through_barrier < 0).any()
    ):
        raise ValueError("Rejection components do not reconcile")

    def totals(part):
        return dict(
            trades=len(part),
            losses=int(part.loss.sum()),
            net=round(float(part.net.sum()), 2),
            losses_net=round(float(part.loc[part.loss, "net"].sum()), 2),
            over=int(part.over.sum()),
            over_dollars=round(float(part.excess.clip(lower=0).sum()), 2),
        )

    result = {}
    for case, subset in rows.groupby("scenario"):
        replay = rejects.loc[rejects.scenario.eq(case)]
        result[case] = dict(
            all=totals(subset),
            groups={name: totals(part) for name, part in subset.groupby("q_result")},
            rejects={
                name: part[sums + ["excess"]].sum().to_dict()
                for name, part in (("all", replay), ("over", replay.loc[replay.over]))
            },
            worst=subset.nsmallest(1, "net")[
                ["date", "s", "side", "visit", "entry", "trigger", "mark", "exit", "risk", "net"]
            ].to_dict(orient="records")[0],
        )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model15"))
    root = cli.parse_args().root
    report = attribution(
        *(pd.read_csv(root / (name + ".csv.gz")) for name in ("portfolio", "learn", "timing"))
    )
    (root / "loss.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
