"""Create private trigger-time features from observed prefixes only. Never read fills here."""

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from quant.m3_replay import context, tape
from quant.m4_context import _options
from quant.m4_replay import DATA
from quant.m5_panel import write_table
from quant.m6_exit import HOLD, PLANS
from quant.m6_levels import load_walls
from quant.m6_panel import STORE, extra_put, read
from quant.m6_reaction import features


def option_view(maps, cache, trigger, d, price, atr):
    # The five-minute map is usable two seconds after the boundary. Do not
    # forward-fill missing slots and never carry the last map past 16:00.
    k = (trigger - 55802) // 300 if trigger < 79200 else -1
    wall = maps.get(k)
    values = {}
    _options(values, wall, maps.get(k - 1), d, price, atr)
    values.update(extra_put(cache, wall, 55800 + 300 * k))
    return {"r_new_" + name: float(value) for name, value in values.items()}


def prefix(a, times, maps, cache, s, trigger, plan, lo, hi, price, d, atr):
    i, j = times.searchsorted([s, trigger])
    if i > j or j >= len(a) or times[i] != s or times[j] != trigger:
        raise ValueError("Missing contact or trigger")
    window = a[i : j + 1]
    x = features(window, lo, hi, price, d, atr)
    x.update(option_view(maps, cache, trigger, d, price, atr))
    x["r_deadline_left"] = (s + HOLD[plan] - trigger) / 60.0
    if x["r_deadline_left"] <= 0:
        raise ValueError("Trigger outside its plan deadline")
    return dict(trigger_mark=float(a[j, 1]), **x)


def build(year):
    a = read("events", [year])
    cols = ["s", "lo", "hi", "price", "d", "atr"]
    for p in PLANS:
        c = p + "_trigger_s"
        if not (a[c].fillna(-1) == a["slow_" + c].fillna(-1)).all():
            raise ValueError("Trigger depends on execution stress")
        cols.append(c)
    output = []
    for day, contacts in a.groupby("date"):
        series, _ = tape(DATA, day, False)
        times = series[:, 0].astype(int)
        array = context(DATA, "m3walls", day)
        maps = (
            {}
            if array is None
            else {k: tuple(v) for k, v in enumerate(array.tolist()) if np.isfinite(v).all()}
        )
        cache = load_walls(day)
        for s, lo, hi, price, d, atr, *triggers in contacts[cols].itertuples(
            index=False, name=None
        ):
            for plan, clock in zip(PLANS, triggers, strict=True):
                if pd.isna(clock):
                    continue
                if int(clock) != clock:
                    raise ValueError("Trigger must be on a whole second")
                trigger = int(clock)
                values = prefix(series, times, maps, cache, s, trigger, plan, lo, hi, price, d, atr)
                output.append(dict(date=day, s=s, plan=plan, trigger=trigger, **values))
    offers = pd.DataFrame(output)
    if (
        offers.duplicated(["date", "s", "plan"]).any()
        or not np.isfinite(offers.filter(regex="^r_").to_numpy(float)).all()
    ):
        raise ValueError("Invalid trigger features")
    write_table(STORE / f"{year}-offers.parquet", offers)
    return year, len(offers), len(offers.filter(regex="^r_").columns)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, default=list(range(2020, 2027)))
    parser.add_argument("--workers", type=int, default=3, choices=[1, 2, 3])
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        for result in pool.map(build, args.years):
            print(*result, flush=True)
