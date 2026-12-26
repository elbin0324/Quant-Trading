"""Short secondary check. Reuse the 2026 fit and cutoffs with partial one-second paths."""

import numpy as np
import pandas as pd

from quant.m2_sim import sessions
from quant.m3_replay import context, tape
from quant.m4_account import fills
from quant.m5_panel import dump
from quant.m6_exit import PLANS
from quant.m6_levels import load_walls
from quant.m6_panel import DATA, META, PATH, read
from quant.m6_study import get
from quant.m6_train import inputs
from quant.m6c_engine import HISTORY, MINIMUM, PERCENTILE, boundaries, trades
from tools.m6_offers import prefix
from tools.m6_seconds import compare, load_marks
from tools.m6c_fit import OUT, score
from tools.m6c_run import seal


def history():
    # Recreate the ordinary threshold in each window from earlier dates.
    cal = pd.read_csv(OUT / "calibration.csv.gz", float_precision="round_trip")
    live = pd.read_csv(OUT / "offers.csv.gz", float_precision="round_trip")
    combined = pd.concat([cal.loc[cal.year == 2026], live[live.date.str.startswith("2026")]])
    return combined.groupby(["date", "window"]).score.max().unstack()


def secondary(events, peaks):
    x = inputs(events)
    rows = []
    vectors = []
    levels = []
    for day, sample in events.groupby("date"):
        before = peaks[peaks.index < day]
        q = [before[i].dropna().tail(HISTORY) for i in range(3)]
        if min(map(len, q)) < MINIMUM:
            raise ValueError("Insufficient history")
        cutoff = [max(0.0, v.quantile(PERCENTILE)) for v in q]
        a, _ = tape(DATA, day, True)
        times = a[:, 0].astype(int)
        w = load_walls(day)
        grid = context(DATA, "m3walls", day)
        maps = (
            {}
            if grid is None
            else {k: tuple(v) for k, v in enumerate(grid.tolist()) if np.isfinite(v).all()}
        )
        for idx, r in sample.iterrows():
            for p in PLANS:
                t = r[p + "_trigger_s"]
                if pd.isna(t):
                    continue
                if t != int(t) or t != r["slow_" + p + "_trigger_s"]:
                    raise ValueError("Invalid trigger")
                t = int(t)
                v = prefix(a, times, maps, w, r.s, t, p, r.lo, r.hi, r.price, r.d, r.atr)
                row = {k: r[k] for k in META}
                row.update(plan=p, trigger=t, trigger_mark=v.pop("trigger_mark"))
                row.update({k: r[p + "_" + k] for k in PATH})
                vectors.append(dict(**x.loc[idx].to_dict(), plan=p, **v))
                rows.append(row)
                levels.append(cutoff[boundaries(t)])
    scores = score(get(OUT / "fits" / "2026.json"), pd.DataFrame(vectors))
    return trades(pd.DataFrame(rows), "normal", scores, levels), len(rows)


def check():
    events = read("events", ["seconds"])
    marks, coverage = load_marks(events)
    results, n = secondary(events, history())
    closed = fills(results)
    dates = sessions(coverage["first"], coverage["last"])
    daily = closed.groupby("date").size().reindex(dates, fill_value=0)
    return dict(
        coverage=coverage,
        signals=n,
        scheduled=len(dates),
        counts=np.bincount(daily, minlength=4).tolist(),
        valuation=compare(results, marks),
    )


if __name__ == "__main__":
    result = check()
    dump(OUT / "seconds.json", result)
    seal()
    print(result)
