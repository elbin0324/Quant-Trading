"""Recompute V14 precision, calibration and refitted symmetry controls from exports."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m14_learn import TRAIN
from quant.m15_stats import (
    POWER_FACTOR,
    REFITS,
    Months,
    calibration,
    precision,
    slot_weights,
    symmetry,
)
from tools.m13_challenge import DRAWS, FIELDS, PATH, SCENARIOS, SEED, _panel
from tools.m14_challenge import EXTRA, _validated, periods


def _sample(frame, calendar, fee):
    known = frame.loc[frame.net.notna()]
    out = precision(calendar, known.date, known.net)
    out.update(
        opportunities=len(frame),
        unresolved=len(frame) - len(known),
        canceled=int(known.reason.eq("cancel").sum()),
    )
    paid = fee * known.reason.ne("cancel")
    out["gross"] = float((known.net + paid).mean()) if len(known) else None
    out["cost"] = float(paid.mean()) if len(known) else None
    out["forecast"] = float(known.predicted.mean()) if len(known) else None
    out["gross_mde80"] = out["cost"] + out["mde80"] if out["mde80"] is not None else None
    return out


def evaluate(offers, ledger, days):
    """Keep uncertainty on actual known outcomes separate from the paired refits."""
    calendars = periods(offers, days)
    out = dict(draws=DRAWS, seed=SEED, power_factor=POWER_FACTOR, calibration={})
    validated = _validated(offers)
    for scenario, (prefix, fee) in SCENARIOS.items():
        orders = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
        frame = _panel(validated, orders, prefix, fee)
        frame["signed_r"] = offers.signed_r.to_numpy()
        out[scenario] = {}
        out["calibration"][scenario] = {}
        for period in ("all", "recent"):
            if period not in calendars:
                continue
            calendar = Months(calendars[period], DRAWS, SEED)
            rows = frame.loc[frame.date.isin(calendar.days)]
            placed = orders.loc[orders.date.isin(calendar.days)]
            out[scenario][period] = dict(
                all=_sample(rows, calendar, fee),
                approvals=_sample(rows.loc[rows.active], calendar, fee),
                orders=dict(
                    n=len(placed),
                    canceled=int(placed.reason.eq("cancel").sum()),
                    unresolved=int(placed.reason.eq("unresolved").sum()),
                ),
                fills=_sample(rows.loc[rows.fills], calendar, fee),
            )
            pairs = rows.dropna(subset=["long_net", "short_net"])
            if not len(pairs):
                out["calibration"][scenario][period] = None
                continue
            y = (pairs.long_net - pairs.short_net) / (2 * USD * pairs.pts)
            args = calendar, pairs.date, pairs.signed_r, y
            report = calibration(*args)
            report["equal_slot"] = calibration(*args, weight=slot_weights(pairs))
            out["calibration"][scenario][period] = report
    return out


def published(root, draws=REFITS):
    paths = [prefix + key for prefix, _ in SCENARIOS.values() for key in PATH]
    fields = list(dict.fromkeys([*FIELDS, *EXTRA, *TRAIN, *paths]))
    offers = pd.read_csv(root / "offers.csv.gz", usecols=fields, float_precision="round_trip")
    seed = pd.read_csv(root / "seed.csv.gz", usecols=TRAIN, float_precision="round_trip")
    ledger = pd.read_csv(root / "ledger.csv.gz", float_precision="round_trip")
    days = json.loads((root / "summary.json").read_text())["days"]
    if (
        (seed.s.notna() & (seed.date >= "2021")).any()
        or offers.s.isna().any()
        or (offers.date < "2021").any()
    ):
        raise ValueError("Unexpected training sources or forecast period")
    report = evaluate(offers, ledger, days)
    pool = pd.concat(
        [seed, offers[[*TRAIN, "signed_r", "market_r", "v14_side"]]], ignore_index=True
    )
    report["symmetry"], trials = symmetry(pool, draws)
    np.testing.assert_allclose(
        report["calibration"]["normal"]["all"]["vs_zero"],
        report["symmetry"]["date"]["vs_zero"]["observed"],
        atol=1e-12,
        rtol=0,
    )
    return report, trials


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model14"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/model15"))
    args = parser.parse_args()
    report, trials = published(args.root)
    args.out.mkdir(exist_ok=True, parents=True)
    (args.out / "stats.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    trials.to_csv(
        args.out / "stats-refits.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
