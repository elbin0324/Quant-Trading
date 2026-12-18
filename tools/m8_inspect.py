"""Export a compact post-fill excursion profile and decision-time context for every M8 fill."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m5_panel import dump
from quant.m7_account import IDENTITY
from quant.m8_learn import PRIMARY
from tools.m8_panel import load
from tools.m8_train import OUT

CONTEXT = """x_mem_count x_has_ma r_returns r_pressure r_volume_known r_candle_close
             r_candle_wick r_band_time r_reversals r_through r_recoil""".split()


def profile(t, p, r):
    i, j = t.searchsorted([r.entry_s, r.exit_s])
    if not (
        i < j < len(t)
        and t[i] == r.entry_s
        and t[j] == r.exit_s
        and p[i] == r.entry
        and p[j] == r.exit
    ):
        raise ValueError("Tape or execution mismatch")
    move = (p[i : j + 1] - r.entry) * r.side / r.pts
    # Rounded percent of original stop distance. Bins are equal time intervals.
    idx = np.minimum(15, ((t[i : j + 1] - r.entry_s) * 16 // (r.exit_s - r.entry_s)).astype(int))
    bins = []
    for k in range(16):
        v = move[idx == k]
        bins.append([round(100 * m) for m in (min(v), max(v), v[-1])] if len(v) else None)
    return bins


def build():
    a = pd.read_csv(OUT / "ledger.csv.gz", float_precision="round_trip")
    a = a[(a.policy == PRIMARY) & a.scenario.isin(["normal", "both"])].copy()
    if not a.reason.isin(["time", "target", "stop", "gap"]).all():
        raise ValueError("Unresolved order")
    ctx = load(range(2021, 2027))[IDENTITY + CONTEXT]
    b = a.merge(ctx, on=IDENTITY, how="left", validate="many_to_one", sort=False)
    if b[CONTEXT].isna().any().any():
        raise ValueError("Missing context")
    path = {}
    for day, rows in b.groupby("date"):
        raw = read(Path("data/m2") / (day + ".npy"))
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in rows.itertuples():
            path[row.Index] = profile(t, p, row)
    out = []
    for row in b.itertuples():
        out.append(
            dict(
                day=row.date,
                decision=row.trigger,
                contact=row.s,
                plan=row.plan,
                scenario=row.scenario,
                visits=int(row.x_mem_count),
                ma=bool(row.x_has_ma),
                returns=int(row.r_returns),
                pressure=round(row.r_pressure, 3) if row.r_volume_known else None,
                close=round(row.r_candle_close, 3),
                wick=round(row.r_candle_wick, 3),
                dwell=round(row.r_band_time, 3),
                churn=round(row.r_reversals, 3),
                through=round(row.r_through, 3),
                recoil=round(row.r_recoil, 3),
                bins=path[row.Index],
            )
        )
    return out


if __name__ == "__main__":
    result = build()
    dump(OUT / "inspect.json", result)
    print(len(result), "resolved reaction trades")
