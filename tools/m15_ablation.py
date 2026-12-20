"""One exploratory simplification with the same account, clocks and gate."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m4_account import daily_pnl, interval
from quant.m15_account import CASES, describe, inputs, route
from quant.m15_learn import ID, _fraction, _logistic, decision, initial_visits, outcomes


def reduced(rows):
    b = 0.25 * np.ceil(2 * rows.excursion.to_numpy())
    position = rows.d.to_numpy() * (rows.visit - rows.level).to_numpy() / b
    x = np.clip(
        np.column_stack(
            (np.ones(len(b)), position, np.log2(b / 2), np.log2(rows.current_atr / rows.atr))
        ),
        -4,
        4,
    )
    p0 = (1 + position) / 2
    dates = rows.date.str[:4].astype(int).to_numpy()
    q = outcomes(rows).q.to_numpy()
    coefficients = {}
    gross = np.full(len(rows), np.nan)
    for y in sorted(set(dates[dates > 2020])):
        train = (dates < y) & np.isfinite(q)
        test = dates == y
        if not train.any():
            raise ValueError("Missing history")
        beta = _logistic(x[train], p0[train], q[train])
        coefficients[str(y)] = beta.tolist()
        gross[test] = 10 * b[test] * (_fraction(p0[test], x[test] @ beta) - p0[test])
    offers = rows[ID].loc[dates > 2020].copy()
    offers["reduced_gross"] = gross[dates > 2020]
    offers["reduced_side"] = decision(offers.d, offers.reduced_gross)
    return offers, coefficients


def study(panel, days):
    reduced_panel = panel.assign(hit_gross=panel.reduced_gross, hit_side=panel.reduced_side)
    group = np.select(
        [
            panel.hit_side.ne(0) & panel.reduced_side.ne(0),
            panel.hit_side.ne(0),
            panel.reduced_side.ne(0),
        ],
        ["both", "full_only", "reduced_only"],
        default="neither",
    )
    report = {}
    ledgers = []
    for scenario in CASES:
        full = route(panel, "hit", scenario)
        small = route(reduced_panel, "hit", scenario)
        ledgers.append(small.assign(policy="reduced"))
        report[scenario] = {}
        for period, dates in (("all", days), ("recent", [d for d in days if d >= "2025"])):
            delta = daily_pnl(full, dates) - daily_pnl(small, dates)
            compare = panel.loc[panel.date.isin(dates)]
            report[scenario][period] = dict(
                full=describe(full, dates),
                reduced=describe(small, dates),
                groups={
                    name: int(np.sum((group == name) & panel.date.isin(dates)))
                    for name in ("both", "full_only", "reduced_only", "neither")
                },
                opposite=int((compare.hit_side * compare.reduced_side < 0).sum()),
                net=round(float(delta.sum()), 2),
                per_day=float(delta.mean()),
                ci=interval(delta, dates),
            )
    return report, pd.concat(ledgers, ignore_index=True)


def run(root):
    days = json.loads((root / "accounts.json").read_text())["days"]
    timing, learn = (
        pd.read_csv(root / (k + ".csv.gz"), float_precision="round_trip")
        for k in ("timing", "learn")
    )
    scores, fits = reduced(initial_visits(timing))
    panel = inputs(timing, learn, days).merge(scores, on=ID, how="left", validate="one_to_one")
    if panel.reduced_side.isna().any():
        raise ValueError("Incomplete forecasts")
    report, ledger = study(panel, days)
    for scenario, periods in report.items():
        for period, item in periods.items():
            print(
                scenario,
                period,
                item["groups"],
                item["reduced"]["n"],
                item["reduced"]["net"],
                item["net"],
                item["ci"],
            )
    (root / "ablation.json").write_text(
        json.dumps(dict(fits=fits, results=report), indent=2, allow_nan=False) + "\n"
    )
    for name, f in [("ablation", scores), ("reduced-orders", ledger)]:
        f.to_csv(root / (name + ".csv.gz"), index=False, compression={"method": "gzip", "mtime": 0})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model15"))
    run(parser.parse_args().root)
