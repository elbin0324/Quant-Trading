"""V16 paired pre-routing forecasts, rejection and opportunity comparisons."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m15_account import inputs
from quant.m15_learn import outcomes
from quant.m16_paths import KEY
from quant.m16_stats import FORECASTS, WIDE, diagnostics, validate
from tools.m13_challenge import DRAWS, SEED, Months


def _join(panel, table):
    result = panel.merge(table, on=KEY, how="outer", validate="one_to_one", indicator="_aligned")
    if not result["_aligned"].eq("both").all():
        raise ValueError("Missing or extra V16 visit")
    return result.drop(columns="_aligned")


def study(panel, days):
    if not days or sorted(set(days)) != days or not set(panel.date).issubset(days):
        raise ValueError("Invalid calendar for V16 comparisons")
    if panel.duplicated(KEY).any():
        raise ValueError("Duplicate V16 observation")
    validate(panel)
    calendars = dict(
        all=days,
        recent=[d for d in days if d >= "2025-01-01"],
        no_volume=[d for d in days if d >= "2026-08-01"],
    )
    for year in sorted({d[:4] for d in days}):
        calendars[year] = [d for d in days if d.startswith(year)]
    result = dict(draws=DRAWS, seed=SEED)
    for label, dates in calendars.items():
        if dates:
            frame = panel.loc[panel.date.isin(dates)]
            result[label] = diagnostics(frame, Months(dates, frame.date))
    return result


def published(root=Path("artifacts/model16"), prior=Path("artifacts/model15")):
    days = json.loads((prior / "accounts.json").read_text())["days"]
    timing = pd.read_csv(prior / "timing.csv.gz", float_precision="round_trip")
    v15 = pd.read_csv(prior / "learn.csv.gz", float_precision="round_trip")
    base = inputs(timing, v15, days)
    targets = outcomes(base)
    pd.testing.assert_frame_equal(base[targets.columns], targets, check_exact=True)
    paths = pd.read_csv(root / "paths.csv.gz", usecols=KEY + WIDE, float_precision="round_trip")
    scores = pd.read_csv(
        root / "learn.csv.gz", usecols=KEY + FORECASTS, float_precision="round_trip"
    )
    panel = _join(_join(base, paths[paths.date.ge("2021")]), scores)
    return study(panel, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model16"))
    parser.add_argument("--prior", type=Path, default=Path("artifacts/model15"))
    args = parser.parse_args()
    report = published(args.root, args.prior)
    (args.root / "stats.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
