"""Audit Model 7 forecast errors and annual participation limits without changing trades."""

import argparse
import json
from collections import Counter
from math import ceil

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m4_account import fills
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_study import get
from quant.m6c_verify import CALENDAR
from quant.m7_account import IDENTITY, account, summary
from quant.m7_learn import COST, NAMES
from tools.m7_diagnosis import means
from tools.m7_panel import OUT, ROOT
from tools.m7_study import LOCK, data

HIGH_COST = SCENARIOS["fees"][1] / 100


def counts(a):
    return dict(
        offers=len(a), dates=a.date.nunique(), windows=len(a.drop_duplicates(["date", "window"]))
    )


def cadence(a, dates, model):
    """Necessary conditions with one fill per window. Include every trigger before outcomes."""
    gross = a[model].abs()
    window = gross.groupby([a.date, a.window]).max()
    day = window.groupby(level="date").max()
    required = ceil(0.8 * len(dates))

    def boundary(peaks, n):
        # All comparisons are strict. A charge equal to the nth maximum already fails.
        return float(peaks.nlargest(n).iloc[-1]) if len(peaks) >= n else None

    by_day = boundary(day, required)
    by_window = boundary(window, len(dates))
    return dict(
        scheduled=len(dates),
        required_dates=required,
        all=counts(a),
        above_cost=counts(a[gross > COST]),
        above_high_cost=counts(a[gross > HIGH_COST]),
        above_limit=counts(a[gross - COST > a[model + "_limit"]]),
        day_boundary=by_day,
        window_boundary=by_window,
        fee_boundary=min(by_day, by_window) if None not in (by_day, by_window) else None,
        peak=float(gross.max()),
        mean_risk=float((USD * a.pts).mean()),
        rms_fraction=float(np.sqrt(np.mean((gross / (USD * a.pts)) ** 2))),
    )


def calibration(a, dates, model):
    """Evaluate signed long forecasts on all known outcomes, including zero on cancellation."""
    if not a.gross.isna().equals(a.reason.eq("unresolved")):
        raise ValueError("Unknown outcome")
    b = a[a.gross.notna()]
    risk = USD * b.pts
    forecast = b[model]
    actual = np.sign(forecast) * b.gross
    mse_change = ((b.gross - forecast) ** 2 - b.gross**2) / risk**2
    result = dict(
        known=len(b),
        unresolved=len(a) - len(b),
        cancelled=int(b.reason.eq("cancel").sum()),
        **means(dates, b.date, mse_change=mse_change),
        bands={},
    )
    cut = forecast.abs()
    for label, mask in (
        ("below", cut <= COST),
        ("ordinary_only", (cut > COST) & (cut <= HIGH_COST)),
        ("both", cut > HIGH_COST),
    ):
        if mask.any():
            result["bands"][label] = dict(
                n=int(mask.sum()),
                predicted=float(cut[mask].mean()),
                mean_risk=float(risk[mask].mean()),
                **means(
                    dates,
                    b.date[mask],
                    absolute=b.gross[mask].abs(),
                    absolute_fraction=b.gross[mask].abs() / risk[mask],
                    gross=actual[mask],
                    error=actual[mask] - cut[mask],
                ),
            )
    return result


def executed(orders, model, dates=None):
    r = fills(orders)
    out = dict(
        n=len(r), active=r.date.nunique(), unresolved=int(orders.reason.eq("unresolved").sum())
    )
    if r.empty:
        return out
    forecast = r[model].abs()
    error = r.gross - forecast
    movement = r.gross.abs().sum()
    out.update(
        predicted_gross=round(float(forecast.sum()), 2),
        gross=round(float(r.gross.sum()), 2),
        cost=round(float(r.cost.sum()), 2),
        predicted_net=round(float((forecast - r.cost).sum()), 2),
        net=round(float(r.net.sum()), 2),
        error=round(float(error.sum()), 2),
        mean_absolute_move=float(movement / len(r)),
        correct_share=float(r.gross.clip(lower=0).sum() / movement) if movement else None,
        required_share=float(0.5 + r.cost.sum() / (2 * movement)) if movement else None,
    )
    if dates is not None:
        # Average over permutations of the observed signs within each month and window.
        side_mix = r.groupby([r.date.str[:7], r.window]).side.transform("mean")
        mix = side_mix * r.side * r.gross
        out["means"] = means(
            dates,
            r.date,
            predicted=forecast,
            gross=r.gross,
            error=error,
            net=r.net,
            matched_mix=mix,
            incremental=r.gross - mix,
        )
    return out


def audit(stage, published=False):
    years = STAGES[stage]
    dates = [d for d in CALENDAR if int(d[:4]) in years]
    if published:
        report = get(OUT / "summary.json")
        tables = report["periods"][stage]

        def read(name):
            a = pd.read_csv(OUT / f"{name}.csv.gz", float_precision="round_trip")
            return a[a.date.isin(dates)]

        a = read("offers")
        ledger = read("ledger")
    else:
        if stage != "development" and not (ROOT / "final.json").is_file():
            raise ValueError("Complete the frozen study before examining later periods")
        report = get(ROOT / f"{stage}.json")
        tables = report["tables"]
        a = pd.concat([data([year])[0] for year in years], ignore_index=True)
    days = [d for d in report["days"] if d["date"] in dates]
    observed = a.date.value_counts()
    if (
        [d["date"] for d in days] != dates
        or any(observed.get(d["date"], 0) != d["offers"] for d in days)
        or not a.date.isin(dates).all()
        or a.duplicated(IDENTITY).any()
        or report["winner"] != get(LOCK)["winner"]
    ):
        raise ValueError("Study dates, signals or selection changed")
    result = dict(winner=report["winner"], calendar=Counter(d["status"] for d in days), models={})
    for model in NAMES:
        if published:
            orders = ledger[(ledger.policy == model) & (ledger.scenario == "normal")]
            keys = pd.MultiIndex.from_frame(orders[IDENTITY])
            matches = a.set_index(IDENTITY).loc[keys]
            if not np.array_equal(orders[model], matches[model]):
                raise ValueError("Ledger and trigger forecasts disagree")
        else:
            orders = account(a, model, "normal")
        if summary(orders, dates) != tables[model]["normal"]:
            raise ValueError(f"Ordinary account mismatch for {stage} {model}")
        result["models"][model] = stats = dict(fills=executed(orders, model, dates), annual={})
        if not published:
            stats["calibration"] = calibration(a, dates, model)
        for y in map(str, years):
            year = a[a.date.str.startswith(y)]
            scheduled = [d for d in dates if d.startswith(y)]
            stats["annual"][y] = dict(
                cadence=cadence(year, scheduled, model),
                fills=executed(orders[orders.date.str.startswith(y)], model),
            )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    flags = cli.add_mutually_exclusive_group()
    flags.add_argument("--development", action="store_true", help="Use only 2021–23")
    flags.add_argument("--published", action="store_true", help="Skip private trigger outcomes")
    args = cli.parse_args()
    stages = ("development",) if args.development else STAGES
    print(json.dumps({s: audit(s, args.published) for s in stages}, indent=2, allow_nan=False))
