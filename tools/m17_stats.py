"""V17 performance on paired clock outcomes, before funding and occupancy."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m15_account import CASES
from quant.m17_learn import BREADTH, CLOCK, ID, inputs
from quant.m17_stats import PATHS, SCORES, diagnostics, validate
from tools.m13_challenge import DRAWS, SEED, Months


def load(root):
    def read(name, columns):
        return pd.read_csv(root / f"{name}.csv.gz", usecols=columns, float_precision="round_trip")

    features = inputs(read("clock", CLOCK), read("breadth", BREADTH))
    full = features.merge(
        read("paths", ID + PATHS), on=ID, how="outer", validate="one_to_one", indicator=True
    )
    if not full.pop("_merge").eq("both").all():
        raise ValueError("Missing or extra execution row")
    data = full.merge(
        read("learn", ID + SCORES), on=ID, how="outer", validate="one_to_one", indicator=True
    )
    expected = data.date.ge("2021").map({True: "both", False: "left_only"})
    if not data.pop("_merge").eq(expected).all():
        raise ValueError("Missing or extra forecasts")
    validate(data.loc[data.date.ge("2021")])
    return data.sort_values(ID, ignore_index=True)


def study(a, days):
    if not days or days != sorted(set(days)) or not set(a.date).issubset(days):
        raise ValueError("Invalid scheduled calendar")
    out = dict(draws=DRAWS, seed=SEED)
    periods = dict(all=days, recent=[d for d in days if d >= "2025"])
    for year in sorted({d[:4] for d in days}):
        periods[year] = [d for d in days if d.startswith(year)]
    for period, calendar in periods.items():
        if not calendar:
            continue
        out[period] = {}
        panel = a[a.date.isin(calendar)]
        for group, frame in (("cash", panel[panel.cash.eq(1)]), ("all_hours", panel)):
            sampler = Months(calendar, frame.date)
            out[period][group] = {
                k: diagnostics(frame, sampler, pre, cents / 100, cash=group == "cash")
                for k, (pre, cents, _) in CASES.items()
            }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    parser.add_argument("--prior", type=Path, default=Path("artifacts/model15"))
    args = parser.parse_args()
    days = json.loads((args.prior / "accounts.json").read_text())["days"]
    data = load(args.root)
    report = study(data.loc[data.date.ge("2021")], days)
    (args.root / "stats.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
