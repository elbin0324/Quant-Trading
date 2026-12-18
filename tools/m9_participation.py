"""How much participation would entering below the estimated cost recover?"""

import numpy as np
import pandas as pd

from quant.m4_account import fills
from quant.m5_panel import dump
from quant.m6_account import STAGES
from quant.m6c_engine import HISTORY, MINIMUM, PERCENTILE
from quant.m6c_verify import CALENDAR
from quant.m9_account import COST, SCREENS, decomposition, route, screen
from quant.m9_exit import EXITS
from tools.m9_paths import load_paths
from tools.m9_study import OUT, PAIR, check, summarize, table


def raw_limit(q, cal, key):
    result = pd.Series(index=q.index, dtype=float)
    for year, live in q.groupby(q.date.str[:4]):
        mixed = pd.concat([cal[cal.year == int(year)], live], ignore_index=True)
        mixed["raw"] = screen(mixed, key) - COST
        maxima = mixed.groupby(["window", "date"]).raw.max()
        cut = maxima.groupby(level=0).transform(
            lambda b: b.shift().rolling(HISTORY, min_periods=MINIMUM).quantile(PERCENTILE)
        )
        result.loc[live.index] = cut.reindex(
            pd.MultiIndex.from_frame(live[["window", "date"]])
        ).to_numpy()
    if result.isna().any():
        raise ValueError("Insufficient trailing peak history")
    np.testing.assert_allclose(result.clip(lower=0), q[key + "_limit"], rtol=0, atol=1e-10)
    return result


def diagnostic(q, key, limits, mapped=False):
    """Preserve the exact comparison by screening first, then use a positive proxy rank.

    Within each decision batch, dense ranks preserve order and ties. All original
    dollar estimates are used for reporting, never the placeholder ranks.
    """
    z = q.copy()
    scores = screen(q, key) - COST
    accepted = scores > limits
    if key == "rule" or mapped:
        z["choice"] = np.where(q.family.isin(["rejection", "fail_break"]), "quick", "runner")
    elif key != "joint":
        z["choice"] = "base"
    rank = scores.groupby([q.date, q.trigger]).rank(method="dense")
    z["joint"] = np.where(accepted, rank + COST, 0.0)
    z["joint_limit"] = 0.0
    return z


def expected(q, b, key):
    a = fills(b)
    scores = screen(q, key).loc[a.index] - COST
    low = a[scores <= 0]
    return dict(
        below=len(low),
        below_cost=round(float(low.cost.sum()), 2),
        below_net=round(float(low.net.sum()), 2),
        below_days=low.date.nunique(),
        screen_net=round(float(scores.sum()), 2),
        by_family={
            f: dict(n=len(r), net=round(float(r.net.sum()), 2)) for f, r in low.groupby("family")
        },
    )


def flag_incomplete(items):
    """Keep only descriptive totals of completed trades for incomplete accounts."""
    for key, x in items.items():
        partial = bool(x["unresolved"])
        x["completed_only"] = partial
        if partial:
            x["ci"] = None
            x["ending"] = None
        if "effect" in x:
            e = x["effect"]
            e["incomplete"] = bool(
                partial
                or (key != "mapped_ordinary" and items["joint"]["unresolved"])
                or e["unresolved"]
            )
            if e["incomplete"]:
                e.update(change=None, ci=None)


def run():
    check()
    result = {}
    for stage, years in STAGES.items():
        q = table(years, "pred")
        cal = table(years, "cal")
        days = [day for day in CALENDAR if int(day[:4]) in years]
        cut = {k: raw_limit(q, cal, k) for k in SCREENS}
        result[stage] = {}
        for scenario, delay in zip(PAIR, [6, 12], strict=True):
            paths = load_paths(years, delay, q)
            items = result[stage][scenario] = {}
            for key in SCREENS:
                z = diagnostic(q, key, cut[key])
                a = route(z, paths, "joint", scenario)
                if key == "simple":
                    a["policy"] = "simple"
                items[key] = dict(**summarize(a, days, q), **expected(q, a, key))
                if key == "joint":
                    reference = a
                    for name in EXITS:
                        policy = "fix_" + name
                        b = route(z, paths, policy, scenario)
                        items[policy] = dict(
                            **summarize(b, days, q),
                            **expected(q, b, key),
                            effect=decomposition(z, paths, a, b, policy, scenario, days),
                        )
            for label, threshold in [("mapped", cut["joint"]), ("mapped_ordinary", q.joint_limit)]:
                z = diagnostic(q, "joint", threshold, mapped=True)
                a = reference if label == "mapped" else route(q, paths, "joint", scenario)
                b = route(z, paths, "joint", scenario)
                items[label] = dict(
                    **summarize(b, days, q),
                    **expected(q, b, "joint"),
                    effect=decomposition(z, paths, a, b, "joint", scenario, days),
                )
            flag_incomplete(items)
            print(
                stage,
                scenario,
                [(k, x["n"], x["net"], x["below"]) for k, x in items.items()],
                flush=True,
            )
    return result


if __name__ == "__main__":
    dump(OUT / "participation.json", run())
