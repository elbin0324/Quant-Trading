"""Separate Model 7 replay on partial one-second ES trades, repriced at exact MES clocks."""

import argparse
import json

import duckdb
import numpy as np
import pandas as pd

from quant.m2_sim import sessions
from quant.m3_replay import context, tape
from quant.m4_account import fills
from quant.m4_freeze import digest
from quant.m4_replay import encode
from quant.m5_panel import write_table
from quant.m6_exit import PLANS
from quant.m6_levels import load_walls
from quant.m6_panel import DATA, STORE, read
from quant.m6_study import get
from quant.m6c_engine import HISTORY, MINIMUM, PERCENTILE, boundaries
from quant.m7_account import IDENTITY, account, assemble
from quant.m7_learn import COST, NAMES, apply_limits, predict
from tools.m6_offers import prefix
from tools.m6_seconds import compare, load_marks, lookup
from tools.m7_context import features
from tools.m7_panel import OUT, ROOT, load, year_panel
from tools.m7_study import check

FIT = OUT / "fits" / "2026.json"


def build():
    """Extract contacts and reaction prefixes off the one-second clock throughout."""
    events = read("events", ["seconds"])
    offers = []
    for day, group in events.groupby("date"):
        a, _ = tape(DATA, day, True)
        t = a[:, 0].astype(int)
        grid = context(DATA, "m3walls", day)
        maps = (
            {}
            if grid is None
            else {k: tuple(v) for k, v in enumerate(grid.tolist()) if np.isfinite(v).all()}
        )
        walls = load_walls(day)
        for r in group.itertuples(index=False):
            for plan in PLANS:
                field = plan + "_trigger_s"
                trigger = getattr(r, field)
                slow = getattr(r, "slow_" + field)
                if pd.isna(trigger) and pd.isna(slow):
                    continue
                if trigger != slow or trigger != int(trigger):
                    raise ValueError("Expected the same whole-second trigger at both delays")
                values = prefix(
                    a, t, maps, walls, r.s, int(trigger), plan, r.lo, r.hi, r.price, r.d, r.atr
                )
                offers.append(dict(date=day, s=r.s, plan=plan, trigger=int(trigger), **values))
    frame = pd.DataFrame(offers)
    if (
        frame.duplicated(["date", "s", "plan"]).any()
        or not np.isfinite(frame.filter(regex="^r_").to_numpy(float)).all()
    ):
        raise ValueError("Invalid seconds offers")
    write_table(STORE / "seconds-offers.parquet", frame)
    _, n, days, reasons = year_panel(("seconds", features(events.date.unique())))
    return dict(offers=len(frame), signals=n, signal_days=days, reasons=reasons)


def history(last, model):
    """Use only forecasts from the regular archive under the January 2026 fit."""
    with duckdb.connect(config={"threads": 1}) as db:
        order = "date, trigger, s, plan"
        cal = db.read_parquet(str(ROOT / "2026-cal.parquet")).order(order).df()
        live = db.execute(
            "SELECT * FROM read_parquet(?) WHERE date < ? ORDER BY date, trigger, s, plan",
            [str(ROOT / "2026-pred.parquet"), last],
        ).df()
        signals = db.execute(
            """SELECT date, s, plan, trigger, COLUMNS('^[xrmz]_')
               FROM read_parquet(?, union_by_name=true)
               WHERE date >= ? AND date < ? ORDER BY date, trigger, s, plan""",
            [[str(ROOT / f"{y}.parquet") for y in (2025, 2026)], model["cutoff"], last],
        ).df()
    archive = pd.concat([cal, live[cal.columns]], ignore_index=True)
    if (
        cal.empty
        or live.empty
        or not cal.date.between("2025-10-01", "2026-01-01", inclusive="left").all()
        or not live.date.between("2026-01-01", last, inclusive="left").all()
        or archive.duplicated(["date", "s", "plan"]).any()
        or not np.isfinite(archive[list(NAMES)].to_numpy()).all()
    ):
        raise ValueError("Expected distinct primary calendar and calibration offers")
    # Verify every archived identity and forecast against the original predictors.
    restored = predict(model, signals)
    if not restored[IDENTITY].equals(archive[IDENTITY]) or not np.allclose(
        restored[list(NAMES)], archive[list(NAMES)], atol=1e-10, rtol=0
    ):
        raise ValueError("Different primary signals or forecasts")
    replay = apply_limits(archive, 2026)
    limits = [k + "_limit" for k in NAMES]
    if not replay[IDENTITY].equals(live[IDENTITY]) or not np.allclose(
        replay[limits], live[limits], atol=1e-12, rtol=0
    ):
        raise ValueError("Primary window thresholds disagree")
    scores = archive[list(NAMES)].abs() - COST
    peaks = (
        scores.groupby([archive.date, boundaries(archive.trigger)])
        .max()
        .rename_axis(["date", "window"])
    )
    return peaks, dict(calibration_offers=len(cal), primary_offers=len(live))


def score(panel, model, peaks):
    """Only earlier primary days can update a threshold. Never append a seconds day."""
    f = predict(model, panel[IDENTITY + model["fields"]])
    w = boundaries(f.trigger.to_numpy())
    depth = []
    for (day, window), idx in f.groupby([f.date, w]).groups.items():
        previous = peaks.xs(window, level="window")
        previous = previous[previous.index < day].tail(HISTORY)
        if len(previous) < MINIMUM or not previous.index.is_unique:
            raise ValueError("Incomplete or duplicated earlier windows")
        depth.append(len(previous))
        cutoff = previous.quantile(PERCENTILE).clip(lower=0)
        for name in NAMES:
            f.loc[idx, name + "_limit"] = cutoff[name]
    return assemble(panel, f), dict(
        window_dates=len(depth), shortest=min(depth), longest=max(depth)
    )


def risk_check(closed, marks):
    """Measure the realized tail without substituting a later quote for missing MES legs."""
    if closed.empty:
        return dict(beyond_120=0)
    worst = closed.loc[closed.net.idxmin()]
    source = marks.loc[worst.date]
    pair = source.loc[[worst.entry_s, worst.exit_s], "mes"]
    report = dict(
        beyond_120=int((closed.net < -120).sum()),
        worst_net_usd=worst.net,
        planned_usd=worst.risk,
        available_legs=int(pair.notna().sum()),
        reason=worst.reason,
    )
    if worst.reason == "stop":
        trigger = source.at[worst.barrier_s, "es"]
        report.update(
            loss_at_breach_points=worst.side * (worst.entry - trigger),
            extra_loss_points=worst.side * (trigger - worst.exit),
            seconds_to_breach=int(worst.barrier_s - worst.entry_s),
            seconds_to_exit_after_breach=int(worst.exit_s - worst.barrier_s),
        )
    return report


def replay(winner):
    model = get(FIT)
    panel = load(["seconds"])
    if (
        model["year"] != 2026
        or model["cutoff"] != "2025-10-01"
        or model["latest"] >= model["cutoff"]
        or panel.empty
        or not panel.date.str.startswith("2026-").all()
    ):
        raise ValueError("Expected the January 2026 model and one-second sample")
    peaks, checked = history(panel.date.max(), model)
    offers, prior = score(panel, model, peaks)
    rows = account(offers, winner, "normal")
    # All ES decisions are complete before matching MES prices.
    events = read("events", ["seconds"])
    marks, coverage = load_marks(events)
    lookup(marks, offers, "trigger", "trigger_mark")
    valuation = compare(rows, marks)
    days = sessions(coverage["first"], coverage["last"])
    closed = fills(rows)
    counts = closed.groupby("date").size().reindex(days, fill_value=0)
    if int(counts.sum()) != valuation["closed"] or counts.max() > 3:
        raise ValueError("Inconsistent daily totals")
    return dict(
        winner=winner,
        fit_sha256=digest(FIT),
        trained_through=model["latest"],
        calibration_start=model["cutoff"],
        history={**prior, **checked},
        coverage=coverage,
        signals=len(offers),
        signal_days=int(offers.date.nunique()),
        above_limit=int((offers[winner].abs() - COST > offers[winner + "_limit"]).sum()),
        scheduled=len(days),
        counts=np.bincount(counts, minlength=4).tolist(),
        windows=np.bincount(closed.window.to_numpy(int), minlength=3).tolist(),
        cost_usd=COST,
        valuation=valuation,
        risk=risk_check(closed, marks),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=("build", "replay"))
    step = cli.parse_args().step
    winner = check()
    result = build() if step == "build" else replay(winner)
    print(json.dumps(result, allow_nan=False, default=encode, indent=2))


if __name__ == "__main__":
    main()
