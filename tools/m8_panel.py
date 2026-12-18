"""Build private Model 8 reaction panels from an ES map with no option levels."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from quant import m4_context, m4_market, m5_quality, m6_exit, m7_exit
from quant.m3_replay import context, days_from, tape
from quant.m5_panel import cleaned, write_table
from quant.m6_panel import DATA, extra_put, scan
from quant.m7_state import PLANS, prepare
from tools.m6_offers import prefix
from tools.m7_context import features
from tools.m7_panel import previous_close

ROOT = Path("artifacts/m8_private")
ORDER = ["date", "trigger", "s", "plan"]
YEARS = [*map(str, range(2020, 2027)), "seconds"]
OPTION_COLUMNS = "ctx_opt_|fixed_put_|x_wall_level"


def daily(job):
    """Scan a fresh map. Neither the current scan nor its history sees any option levels."""
    day, seconds, refs, lagged = job
    if m5_quality.roll_window(day):
        return None
    a, _ = tape(DATA, day, seconds)
    t, p = a[:, 0].astype(int), a[:, 1]
    if (
        not len(t)
        or (np.diff(t) <= 0).any()
        or (t != a[:, 0]).any()
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (p % 0.25).any()
    ):
        raise ValueError("Invalid ES observations")
    raw = context(DATA, "m3bars", day)
    bars = {int(m): tuple(b) for m, *b in raw.tolist()} if raw is not None else {}
    levels, prior = refs
    events = [e for e, _ in scan(day, a, bars, levels, walls={}, items=[], seconds=seconds)]
    status = m5_quality.assess(day, a, [e["i"] for e in events], seconds=seconds, data=DATA)
    series, news = m4_market.macro(DATA)
    flow = context(DATA, "m4flow", day)
    rows = []
    for e, ok, quality in zip(events, status.ok, status.quality, strict=True):
        if not ok:
            continue
        s, i, d = e["s"], e["i"], e["side"]
        geom = e["lo"], e["hi"], e["price"], d, e["atr"]
        # Only the trigger clocks from the original watches survive. In particular,
        # an unfilled order still contributes to the opportunity stream.
        plans = m6_exit.replay(day, t, p, i, *geom)
        x = e["x"]
        x.update(m4_context.features(a, i, d, e["price"], e["atr"], None, None, e["start"]))
        x.update(m4_market.features(a, e, prior, raw, day, series, news))
        x.update(m4_market.flow_features(flow, s, a[i, 2], d))
        x.update(extra_put(None, None, s))
        values = cleaned(e, t, p)
        values.pop("x_hold_age")
        if s < 8100:
            for key in ("x_market_vix_prior", "x_market_vix_short", "x_market_vix_term"):
                values[key] = 0.0
        base = {k: e[k] for k in ("atr", "level", "price", "lo", "hi", "mark")}
        base.update(d=d, quality=quality, **dict(sorted(values.items())))
        for plan in PLANS:
            trigger = plans[plan]["trigger_s"]
            if trigger is None or not m7_exit.eligible(day, trigger):
                continue
            state = prefix(a, t, {}, None, s, trigger, plan, *geom)
            rows.append(dict(date=day, s=s, plan=plan, trigger=trigger, **state, **base))
    if not rows:
        return None
    offers = pd.DataFrame(rows).sort_values(ORDER, ignore_index=True)
    predictors = prepare(day, a, offers, lagged, previous_close(day))
    outcomes = []
    for i, pts in zip(t.searchsorted(offers.trigger), predictors.z_pts, strict=True):
        ordinary = m7_exit.replay(day, t, p, i, pts, 6)
        slow = m7_exit.replay(day, t, p, i, pts, 12)
        outcomes.append({**ordinary, **{"slow_" + k: v for k, v in slow.items()}})
    # Some entire days have no barrier touches. Give these nullable clocks
    # their annual dtype explicitly before combining daily tables.
    labels = pd.DataFrame(outcomes).astype({"barrier_s": float, "slow_barrier_s": float})
    return pd.concat([offers, predictors, labels], axis=1)


def validate(result):
    if not result.columns.is_unique or result.duplicated(["date", "s", "plan"]).any():
        raise ValueError("Duplicate signal or field")
    if not result[ORDER].equals(result[ORDER].sort_values(ORDER)):
        raise ValueError("Unexpected data order")
    if not np.isfinite(result.filter(regex="^[xrmz]_").to_numpy(float)).all():
        raise ValueError("Invalid predictors")
    if (
        result.filter(regex=OPTION_COLUMNS).to_numpy().any()
        or result.level.str.endswith("_wall").any()
    ):
        raise ValueError("Option levels or features in price-only map")


def build(years, workers=3):
    ROOT.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    dates = days_from(DATA)
    groups = {
        y: days_from(DATA, True) if y == "seconds" else [d for d in dates if d.startswith(y)]
        for y in map(str, years)
    }
    wanted = {d for days in groups.values() for d in days}
    refs = m4_market.prior_days(DATA, max(wanted))
    lagged = features(sorted(wanted))
    with ProcessPoolExecutor(workers) as pool:
        for year, days in groups.items():
            jobs = [(d, year == "seconds", refs[d], lagged[d]) for d in days]
            parts = list(pool.map(daily, jobs))
            result = pd.concat(parts, ignore_index=True)
            validate(result)
            write_table(ROOT / f"{year}.parquet", result)
            print(
                year, len(result), result.date.nunique(), round(monotonic() - start, 1), flush=True
            )


def load(years):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        refs = [str(ROOT / f"{y}.parquet") for y in years]
        return db.read_parquet(refs, union_by_name=True).order(",".join(ORDER)).df()


def check(year):
    """Optional parity audit against archived Model 7. Never used for building panels."""
    from tools import m7_panel

    current, original = load([year]), m7_panel.load([year])
    validate(current)
    if not current.columns.equals(original.columns):
        raise ValueError("Schema differs from Model 7")
    mapped = {file.stem for file in (DATA / "m3walls").glob("*.npy")}
    # Compare whole dates only. A wall can change other levels and later contacts.
    a = current.loc[~current.date.isin(mapped)].reset_index(drop=True)
    b = original.loc[~original.date.isin(mapped)].reset_index(drop=True)
    if not a.equals(b):
        raise ValueError(f"Model 7 parity failed on dates without maps in {year}")
    pairs = current[ORDER].merge(
        original[ORDER], on=ORDER, how="outer", validate="one_to_one", indicator=True
    )
    counts = pairs["_merge"].value_counts()
    return dict(
        year=year,
        signals=len(current),
        signal_dates=current.date.nunique(),
        unchanged_unmapped_dates=a.date.nunique(),
        unchanged_unmapped_signals=len(a),
        common=int(counts.both),
        m8_only=int(counts.left_only),
        m7_only=int(counts.right_only),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", default=YEARS, choices=YEARS)
    cli.add_argument("--workers", type=int, default=3, choices=(1, 2, 3))
    cli.add_argument("--check", action="store_true", help="Check existing panels against Model 7")
    args = cli.parse_args()
    if args.check:
        for y in args.years:
            print(json.dumps(check(y)), flush=True)
    else:
        build(args.years, args.workers)
