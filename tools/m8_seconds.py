"""Check frozen Model 8 reactions on partial one-second ES data and exact MES marks."""

import json

import duckdb
import numpy as np
import pandas as pd

from quant.m2_sim import sessions
from quant.m3_replay import days_from, tape
from quant.m4_account import fills
from quant.m4_freeze import digest
from quant.m4_replay import encode
from quant.m5_quality import roll_window
from quant.m6_panel import DATA
from quant.m6_study import get
from quant.m6c_engine import HISTORY, MINIMUM, PERCENTILE
from quant.m7_learn import COST
from quant.m8_account import assemble, route
from quant.m8_learn import PRIMARY, limits, predict
from quant.m8_options import features
from tools.m6_seconds import compare, lookup
from tools.m7_seconds import risk_check
from tools.m8_panel import ROOT, load, validate
from tools.m8_study import check
from tools.m8_train import OUT, predictors

FIT = OUT / "fits" / "2026.json"


def history(last, model):
    """Rebuild and verify the regular Q4 2025 and earlier 2026 forecast history."""
    with duckdb.connect(config={"threads": 1}) as db:
        cal = db.read_parquet(str(ROOT / "2026-cal.parquet")).order("date,trigger,s,plan").df()
        reg = db.execute(
            "SELECT * FROM read_parquet(?) WHERE date < ? ORDER BY date,trigger,s,plan",
            [str(ROOT / "2026-pred.parquet"), last],
        ).df()
        source = db.execute(
            """SELECT date, s, plan, trigger, d, atr, trigger_mark, mark, price, COLUMNS('^[xrmz]_')
               FROM read_parquet(?, union_by_name=true)
               WHERE date >= ? AND date < ? ORDER BY date,trigger,s,plan""",
            [[str(ROOT / f"{y}.parquet") for y in (2025, 2026)], model["cutoff"], last],
        ).df()
    if (
        cal.empty
        or reg.empty
        or not cal.year.eq(2026).all()
        or not cal.date.between(model["cutoff"], "2026-01-01", inclusive="left").all()
        or not reg.date.between("2026-01-01", last, inclusive="left").all()
        or source.duplicated(["date", "s", "plan"]).any()
    ):
        raise ValueError("Expected uninterrupted forecast history for the January 2026 fit")
    cal = cal.drop(columns="year")
    archive = pd.concat([cal, reg[cal.columns]], ignore_index=True)
    restored = predict(model, source, features(source))
    pd.testing.assert_frame_equal(restored, archive, atol=1e-10, rtol=0)
    pd.testing.assert_frame_equal(limits(archive, 2026), reg, atol=1e-12, rtol=0)
    peaks = (archive[PRIMARY].abs() - COST).groupby([archive.date, archive.window]).max()
    return peaks, dict(calibration_offers=len(cal), primary_offers=len(reg))


def cutoffs(signals, peaks):
    """Partial seconds observations never contribute to window thresholds."""
    result = pd.Series(index=signals.index, dtype=float)
    counts = []
    for (day, window), ids in signals.groupby(["date", "window"]).groups.items():
        previous = peaks.xs(window, level="window")
        previous = previous[previous.index < day].tail(HISTORY)
        if (
            len(previous) < MINIMUM
            or not previous.index.is_unique
            or not previous.index.is_monotonic_increasing
        ):
            raise ValueError("Insufficient or unordered earlier window history")
        counts.append(len(previous))
        result.loc[ids] = max(0, previous.quantile(PERCENTILE))
    return result, dict(window_dates=len(counts), shortest=min(counts), longest=max(counts))


def marks():
    """Use the original paired tape without depending on an earlier model's contact set."""
    dates = days_from(DATA, True)
    frames = {}
    samples = 0
    for day in dates:
        series, mes = tape(DATA, day, True)
        clock, es = series[:, :2].T
        prices = np.r_[es, mes[~np.isnan(mes)]]
        if (
            not np.isfinite(clock).all()
            or (clock % 1).any()
            or (np.diff(clock) <= 0).any()
            or not np.isfinite(prices).all()
            or (prices <= 0).any()
            or (prices % 0.25).any()
        ):
            raise ValueError("Invalid ES or MES observation")
        samples += len(series)
        if not roll_window(day):
            frames[day] = pd.DataFrame(dict(es=es, mes=mes), index=clock.astype(int))
    matched = pd.concat(frames, names=["date", "s"], verify_integrity=True)
    return matched, dict(
        first=dates[0],
        last=dates[-1],
        calendar_days=len(dates),
        roll_days=len(dates) - len(frames),
        calendar_es_seconds=samples,
        nonroll_es_seconds=len(matched),
        nonroll_paired_seconds=int(matched.mes.notna().sum()),
    )


def replay():
    check()
    model = get(FIT)
    panel = load(["seconds"])
    validate(panel)
    if (
        get(OUT / "summary.json")["primary"] != PRIMARY
        or model["year"] != 2026
        or model["cutoff"] != "2025-10-01"
        or model["latest"] >= model["cutoff"]
        or panel.empty
        or not panel.date.str.startswith("2026-").all()
    ):
        raise ValueError("Expected the published January 2026 model and one-second panel")
    peaks, counts = history(panel.date.max(), model)
    x = predictors(panel)
    pred = predict(model, x, features(x))
    pred[PRIMARY + "_limit"], depth = cutoffs(pred, peaks)
    offers = assemble(panel, pred)
    rows = route(offers, PRIMARY, "normal")
    # All selections and exits are fixed before consulting MES.
    market, coverage = marks()
    lookup(market, panel, "s", "mark")
    lookup(market, panel, "trigger", "trigger_mark")
    valuation = compare(rows, market)
    days = sessions(coverage["first"], coverage["last"])
    closed = fills(rows)
    daily = closed.groupby("date").size().reindex(days, fill_value=0)
    if int(daily.sum()) != valuation["closed"] or daily.max() > 3:
        raise ValueError("Unexpected daily count")
    return dict(
        primary=PRIMARY,
        fit_sha256=digest(FIT),
        trained_through=model["latest"],
        calibration_start=model["cutoff"],
        history={**counts, **depth},
        coverage=coverage,
        contacts_with_signals=len(panel[["date", "s"]].drop_duplicates()),
        signals=len(panel),
        signal_days=panel.date.nunique(),
        mapped=int(pred.o_known.sum()),
        above_limit=int((pred[PRIMARY].abs() - COST > pred[PRIMARY + "_limit"]).sum()),
        scheduled=len(days),
        counts=np.bincount(daily, minlength=4).tolist(),
        windows=np.bincount(closed.window.to_numpy(int), minlength=3).tolist(),
        exits=closed.reason.value_counts().to_dict(),
        cost_usd=COST,
        valuation=valuation,
        risk=risk_check(closed, market),
    )


if __name__ == "__main__":
    print(json.dumps(replay(), allow_nan=False, default=encode, indent=2))
