"""Build private Model 9 decision panels from archived Model 8 contacts and tapes."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from quant.m3_replay import tape
from quant.m5_panel import write_table
from quant.m6_panel import DATA
from quant.m7_state import prepare
from quant.m9_events import FAMILIES, ORIGINAL, PLANS, clocks
from tools import m8_panel
from tools.m6_offers import prefix
from tools.m7_context import features
from tools.m7_panel import previous_close

ROOT = Path("artifacts/m9_private")
ORDER = m8_panel.ORDER
YEARS = m8_panel.YEARS
GEOMETRY = ["lo", "hi", "price", "d", "atr"]
CONTACT = ["date", "s", "level", "quality", "mark", *GEOMETRY]


def _original(year):
    """Read archived predictors and trigger identities only. Never read any path labels."""
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        source = db.read_parquet(str(m8_panel.ROOT / f"{year}.parquet"))
        columns = [
            k
            for k in source.columns
            if k in [*CONTACT, "trigger", "plan", "trigger_mark"]
            or k.startswith(("x_", "r_", "m_", "z_"))
        ]
        return source.project(",".join(columns)).order(",".join(ORDER)).df()


def daily(day, a, contacts, lagged, prior):
    """Replay each contact once and construct the complete same-clock batch."""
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
    rows = []
    for s, mark, *geom in contacts[["s", "mark", *GEOMETRY]].itertuples(index=False, name=None):
        i = int(t.searchsorted(s))
        if i == len(t) or t[i] != s or p[i] != mark:
            raise ValueError("Missing or changed contact")
        for event in clocks(day, t, p, i, *geom):
            plan = event["plan"]
            # Use the legacy 30-minute reference for the two new plans.
            # r_deadline_left is descriptive and never schedules an exit.
            reference = plan if plan in ORIGINAL else "break"
            state = prefix(a, t, {}, None, s, event["trigger"], reference, *geom)
            rows.append(dict(date=day, s=s, **event, **state))
    if not rows:
        return pd.DataFrame()
    offers = pd.DataFrame(rows).sort_values(ORDER, ignore_index=True)
    offers = offers.merge(contacts, on=["date", "s"], how="left", validate="many_to_one")
    state = prepare(day, a, offers, lagged, prior)
    for plan in PLANS[len(ORIGINAL) :]:
        state["z_plan_" + plan] = (offers.plan == plan).astype(float)
    return pd.concat([offers, state], axis=1)


def validate(result, source):
    """Require exact parity on every old signal except the richer trailing count."""
    m8_panel.validate(result)
    if result.duplicated(["date", "s", "trigger"]).any():
        raise ValueError("Multiple interpretations at the same contact and trigger")
    if not result.family.isin(FAMILIES).all() or not result.plan.isin(PLANS).all():
        raise ValueError("Unknown reaction")
    if not (
        result.side == np.where(result.family.isin(["rejection", "fail_break"]), -1, 1) * result.d
    ).all():
        raise ValueError("Misaligned trade side")
    if not result.filter(regex="^z_plan_").sum(axis=1).eq(1).all():
        raise ValueError("Expected one plan per decision")
    secondary = result.family.isin(["fail_reject", "fail_break", "retest"])
    if (
        not ((result.parent_trigger > result.s) == secondary).all()
        or not (result.parent_trigger < result.trigger).all()
    ):
        raise ValueError("Invalid parent clock")
    columns = source.columns.drop("z_recent")
    old = result.loc[result.plan.isin(ORIGINAL), columns].reset_index(drop=True)
    pd.testing.assert_frame_equal(old, source[columns], check_exact=True, check_dtype=False)


def annual(year):
    start = monotonic()
    source = _original(year)
    columns = [*CONTACT, *source.filter(regex="^x_").columns]
    contacts = source[columns].drop_duplicates(["date", "s"])
    lagged = features(contacts.date.unique())
    parts = []
    for day, group in contacts.groupby("date"):
        a, _ = tape(DATA, day, year == "seconds")
        parts.append(daily(day, a, group, lagged[day], previous_close(day)))
    result = pd.concat(parts, ignore_index=True)
    validate(result, source)
    write_table(ROOT / f"{year}.parquet", result)
    return year, len(result), result.family.value_counts().to_dict(), round(monotonic() - start, 1)


def build(years, workers=2):
    ROOT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        for summary in pool.map(annual, map(str, years)):
            print(*summary, flush=True)


def load(years):
    """Load one or more annual panels in decision order. Keep seconds separate."""
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        refs = [str(ROOT / f"{y}.parquet") for y in years]
        return db.read_parquet(refs).order(",".join(ORDER)).df()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", default=YEARS, choices=YEARS)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2))
    args = parser.parse_args()
    build(args.years, args.workers)
