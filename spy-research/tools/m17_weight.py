"""Fit the dollar-weighted V17 sensitivity and compare unchanged cash accounts."""

import argparse
import json
from pathlib import Path

from quant import m17_account as account
from quant import m17_weight as sensitivity
from quant.m15_account import CASES
from quant.m16_account import difference
from quant.m17_learn import ID
from quant.m17_stats import validate
from tools.m13_challenge import DRAWS, SEED, Months
from tools.m16_account import read


def evaluate(old, scores, reference):
    new = old.drop(columns=sensitivity.FIELDS).merge(
        scores, on=ID, how="outer", validate="one_to_one"
    )
    days = reference["days"]
    if (
        not days
        or days != sorted(set(days))
        or not set(old.date).issubset(days)
        or not old[ID].equals(new[ID])
    ):
        raise ValueError("Calendar or paired forecasts differ")
    for frame in (old, new):
        validate(frame)
    result = dict(seed=SEED, draws=DRAWS, all={}, recent={})
    for mode, (prefix, _, _) in CASES.items():
        logs = {
            model: [account.route(panel, model, mode) for panel in (old, new)]
            for model in sensitivity.MODELS
        }
        for period, calendar in (("all", days), ("recent", [d for d in days if d >= "2025"])):
            keep = old.date.isin(calendar)
            baseline, weighted = old.loc[keep], new.loc[keep]
            months = Months(calendar, baseline.date)
            result[period][mode] = {}
            for model, (left, right) in logs.items():
                saved = reference["accounts"][model][mode]
                original = account.describe(left, calendar)
                revised = account.describe(right, calendar)
                if period == "recent":
                    saved = saved["recent"]
                    for summary in (original, revised):
                        summary.pop("ending")
                if any(saved[k] != value for k, value in original.items()):
                    raise ArithmeticError("Original cash account changed")
                result[period][mode][model] = dict(
                    original=original,
                    weighted=revised,
                    difference=difference(right, left, calendar),
                    **sensitivity.compare(baseline, weighted, months, model, prefix),
                )
    return result


def run(root):
    original = json.loads((root / "fits.json").read_text())
    accounts = json.loads((root / "accounts.json").read_text())
    clock, breadth, paths, learn = (
        read(root, name) for name in ("clock", "breadth", "paths", "learn")
    )
    scores, fits = sensitivity.forecasts(clock, breadth, paths, original)
    panel = account.join(clock[clock.date.ge("2021")], paths[paths.date.ge("2021")], learn)
    cash = panel.loc[panel.cash.eq(1)].merge(
        breadth[ID + ["c_ok"]], on=ID, how="left", validate="one_to_one"
    )
    report = evaluate(cash.sort_values(ID, ignore_index=True), scores, accounts)
    for name, payload in (("weight-fits", fits), ("weight", report)):
        (root / (name + ".json")).write_text(json.dumps(payload, allow_nan=False, indent=2) + "\n")
    scores.to_csv(root / "weight.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    for period in ("all", "recent"):
        for case, models in report[period].items():
            for model, row in models.items():
                print(
                    period,
                    case,
                    model,
                    row["errors"]["delta"],
                    row["weighted"]["n"],
                    row["weighted"]["net"],
                    row["difference"]["per_day"],
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    run(parser.parse_args().root)
