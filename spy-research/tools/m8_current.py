"""Diagnose the Model 8 primary losing trades on their own historical ES paths."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m5_panel import dump
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m6c_verify import CALENDAR
from quant.m7_account import summary
from tools.m8_losses import diagnostics, ledger, observe, totals
from tools.m8_train import OUT


def audit(folder=OUT, tape=Path("data/m2")):
    account = get(folder / "summary.json")
    a = pd.read_csv(folder / "ledger.csv.gz", float_precision="round_trip")
    a = a[(a.policy == account["primary"]) & (a.scenario == "normal")].copy()
    if not a.reason.isin(["time", "gap", "stop", "target"]).all():
        raise ValueError("Expected fully resolved trades")
    # Reuse the exact M7 symmetric path checker. This is the same exit rule.
    a["policy"] = "original_refit"
    a["max_minutes"] = 90
    a["cue"] = np.where(a.plan.isin(["break", "retest"]), a.d, -a.d)
    a["agreement"] = np.where(a.cue == a.side, "agreed", "overrode")
    a["cue_net"] = (a.gross * a.side * a.cue - a.cost).round(2)
    obs = {}
    for day, parts in a.groupby("date"):
        raw = read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for r in parts.itertuples():
            obs[r.Index] = observe(r, t, p)
    a = a.join(pd.DataFrame.from_dict(obs, orient="index"), validate="1:1")
    result = {}
    for stage, years in STAGES.items():
        days = [d for d in CALENDAR if int(d[:4]) in years]
        r = a[a.date.isin(days)]
        stats = account["periods"][stage][account["primary"]]["normal"]
        if any(stats[k] != v for k, v in summary(r, days).items()):
            raise ValueError("Ledger disagrees with report")
        part = ledger(r, days)
        part["paths"] = diagnostics(r, days)
        part["agreement"] = {}
        for group, b in r.groupby("agreement"):
            part["agreement"][group] = dict(
                **totals(b),
                cue_net=round(float(b.cue_net.sum()), 2),
                by_plan={p: totals(v) for p, v in b.groupby("plan")},
            )
        if (
            round(float(r.cue_net.sum()), 2)
            != account["evidence"][stage]["controls"]["cue"]["matched"]
        ):
            raise ValueError("Unexpected direction comparison")
        result[stage] = part
    return result


if __name__ == "__main__":
    dump(OUT / "current-losses.json", audit())
