"""Four Model 9 entry screens crossed with four two-MES exits, no participation limits."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m9_account import COST
from quant.m9_exit import EXITS
from tools import m9_partial as partial
from tools.m9_paths import load_paths
from tools.m9_study import ORDER, check, table

SCREENS = ("staged", "optimistic", "rule", "joint")
PROTOCOL = Path(__file__).resolve().parents[1] / "docs/m9-open.md"
FIELDS = "date s trigger plan family side atr trigger_mark lo hi z_pts struct_pts".split()


def scores(q):
    """Per-contract gross dollars. The maximum is deliberately subject to selection bias."""
    raw = q[["ev_" + name for name in EXITS]]
    if not np.isfinite(raw.to_numpy(float)).all():
        raise ValueError("Missing exit forecast")
    values = pd.DataFrame(
        dict(
            staged=(q.ev_scalp + q.ev_runner) / 2,
            optimistic=raw.max(axis=1),
            rule=q.rule,
            joint=q.joint,
        )
    )
    if not np.isfinite(values.to_numpy(float)).all():
        raise ValueError("Missing screen")
    return values


def orders(q, score):
    """Retain signal index through each screen's own ordering."""
    if not q.index.equals(score.index):
        raise ValueError("Misaligned screen")
    a = q.loc[score > COST, FIELDS].copy()
    a["score"] = score.loc[a.index] - COST
    # The shared account replaces these reference distances with each actual instruction.
    a["pts"], a["target_pts"] = a.struct_pts, a.z_pts
    return a.sort_values(
        ["date", "trigger", "score", "s", "plan"], ascending=[True, True, False, True, True]
    )


def price(q, selected, tape):
    if len(selected):
        return partial.price(selected, tape)
    # No entries qualify under any screen. Retain a typed empty table for each router.
    fields = "entry_s entry first_s exit_s risk pts gross cost net first_net last_net low high intra_drawdown".split()
    empty = pd.DataFrame(index=q.index[:0], columns=fields, dtype=float)
    for key in ("reason", "first_reason", "last_reason"):
        empty[key] = pd.Series(dtype=str)
    return {(s, k): empty for s in partial.risk.SCENARIOS for k in partial.METHODS}


def audit(paths, archived, selected, scenario):
    """Compare the simultaneous exits against both saved Model 9 one-MES paths."""
    for key, method in (("runners", "runner"), ("targets", "scalp")):
        pair, single = paths[scenario, key], archived[method].loc[selected.index]
        if (
            not pair.index.equals(selected.index)
            or not np.array_equal(pair.pts, selected.struct_pts)
            or not np.array_equal(pair.reason, single.reason)
        ):
            raise ValueError("Misaligned forecast, risk or exit")
        for name in ("entry_s", "entry", "exit_s", "gross"):
            expected = single[name].to_numpy(float) * (2 if name == "gross" else 1)
            if not np.array_equal(pair[name].to_numpy(float), expected, equal_nan=True):
                raise ValueError(f"Archived execution differs on {name}")


def run_screen(candidates, priced, scenario, dates):
    fee = partial.risk.SCENARIOS[scenario][1]
    report = partial.compare(
        candidates, priced, scenario, fee, dates, None, None, unrestricted=True
    )
    for v in report.values():
        if not v["n"]:
            v["ci"] = v["vs_runners"]["paired_ci"] = None
            if "vs_split" in v:
                v["vs_split"]["paired_ci"] = None
        if v["cost"] != partial.usd(2 * v["n"] * fee / 100):
            raise ValueError("Unreconciled expenses")
    return report


def study(tape):
    check()
    protocol = PROTOCOL.read_text().partition("\n## Replay results")[0].rstrip()
    report = dict(
        protocol_sha256=hashlib.sha256(protocol.encode()).hexdigest(),
        exploratory=True,
        unrestricted=True,
        selection_bias="optimistic",
        contracts=2,
        position_cap=partial.CAP,
        session_limit=partial.risk.SESSION / 100,
        screen_counts={},
        periods={},
    )
    for stage, years in partial.risk.STAGES.items():
        dates = [d for d in partial.risk.CALENDAR if int(d[:4]) in years]
        q = table(years, "pred")
        expected = np.where(q.family.isin(["rejection", "fail_break"]), -q.d, q.d)
        if (
            not q.date.isin(dates).all()
            or q.duplicated(ORDER).any()
            or not np.array_equal(q.side, expected)
        ):
            raise ValueError("Invalid Model 9 signal history")
        values = scores(q)
        pool = {name: orders(q, values[name]) for name in SCREENS}
        selected = q.loc[(values > COST).any(axis=1), FIELDS]
        report["screen_counts"][stage] = dict(
            offers=len(q), union=len(selected), **{name: len(a) for name, a in pool.items()}
        )
        priced = price(q, selected, tape)
        result = report["periods"][stage] = {}
        for scenario, (delay, _) in partial.risk.SCENARIOS.items():
            audit(priced, load_paths(years, delay, q), selected, scenario)
            result[scenario] = {
                name: run_screen(a, priced, scenario, dates) for name, a in pool.items()
            }
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--output", type=Path, default=Path("artifacts/model9/open.json"))
    args = cli.parse_args()
    result = study(args.tape)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
