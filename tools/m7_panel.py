"""Build private annual Model 7 tables from the same ES archive and measured reactions."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import sessions
from quant.m3_replay import tape
from quant.m5_panel import write_table
from quant.m5_quality import roll_window
from quant.m6_levels import _previous
from quant.m6_panel import DATA, read
from quant.m6_train import KEY, inputs
from quant.m7_exit import eligible, replay
from quant.m7_state import PLANS, prepare
from tools.m6_joint_run import table
from tools.m7_context import features

ROOT = Path("artifacts/m7_private")
OUT = Path("artifacts/model7")
META = "date s plan trigger trigger_mark atr level price lo hi mark d quality".split()


def previous_close(day):
    prior = _previous(day[:4]).get(day)
    if not prior or roll_window(prior):
        return None
    path = DATA / "m2" / (prior + ".npy")
    if not path.exists():
        return None
    a = np.load(path, allow_pickle=False)
    j = int(a[:, 0].searchsorted(79200))
    if not j or a[j - 1, 0] < 79190 or np.ptp(a[a[:, 0].searchsorted(79020) : j, 1]) == 0:
        return None
    return float(a[j - 1, 1])


def dataset(year):
    rows = read("events", [year])
    prices = rows["date s atr level price lo hi mark d quality".split()].copy()
    x = inputs(rows)
    base = pd.concat([prices, x.drop(columns=KEY)], axis=1)
    q = table(year, "offers")
    mask = q.plan.isin(PLANS) & np.array(
        [eligible(day, s) for day, s in zip(q.date, q.trigger, strict=True)]
    )
    q = q.loc[mask].reset_index(drop=True)
    a = q.merge(base, on=KEY, how="left", validate="many_to_one")
    if len(a) != len(q) or a.atr.isna().any():
        raise ValueError("Missing first contact")
    a.loc[a.s < 8100, ["x_market_vix_prior", "x_market_vix_short", "x_market_vix_term"]] = 0
    return a


def year_panel(job):
    year, daily = job
    a = dataset(year)
    stats = []
    outcomes = []
    for day, g in a.groupby("date", sort=False):
        sample, _ = tape(DATA, day, year == "seconds")
        t = sample[:, 0].astype(int)
        p = sample[:, 1]
        idx = t.searchsorted(g.trigger.to_numpy())
        if not np.array_equal(p[idx], g.trigger_mark):
            raise ValueError("Unexpected trigger mark")
        state = prepare(day, sample, g, daily[day], previous_close(day))
        stats.append(state)
        for i, pts in zip(idx, state.z_pts, strict=True):
            ordinary = replay(day, t, p, i, pts, 6)
            slow = replay(day, t, p, i, pts, 12)
            outcomes.append({**ordinary, **{"slow_" + k: v for k, v in slow.items()}})
    predictors = pd.concat(stats, ignore_index=True)
    if not np.isfinite(predictors.to_numpy()).all():
        raise ValueError("Nonfinite trigger context")
    labels = pd.DataFrame(outcomes)
    result = pd.concat([a, predictors, labels], axis=1)
    if not result.columns.is_unique or not result.date.is_monotonic_increasing:
        raise ValueError("Unexpected data order")
    write_table(ROOT / f"{year}.parquet", result)
    return year, len(result), result.date.nunique(), dict(result.reason.value_counts())


def load(years):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        refs = [str(ROOT / f"{y}.parquet") for y in years]
        return db.read_parquet(refs, union_by_name=True).order("date,trigger,s,plan").df()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    data = features(sessions())
    with ProcessPoolExecutor(args.workers) as pool:
        for item in pool.map(year_panel, [(y, data) for y in args.years]):
            print(item, flush=True)
