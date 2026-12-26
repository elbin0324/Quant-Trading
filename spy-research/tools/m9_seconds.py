"""Check decisions on partial one-second observations without using them in the threshold history."""

import pandas as pd

from quant.m2_sim import sessions
from quant.m4_account import fills
from quant.m5_panel import dump
from quant.m6_study import get
from quant.m9_account import COST, SCREENS, forecast, route, screen
from quant.m9_learn import predict
from tools.m6_seconds import compare, lookup
from tools.m7_seconds import risk_check
from tools.m8_seconds import cutoffs, marks
from tools.m9_direct import predict as predict_direct
from tools.m9_events import load
from tools.m9_paths import load_paths
from tools.m9_study import OUT, check, table
from tools.m9_train import predictors


def run():
    check()
    a = load(["seconds"])
    paths = load_paths(["seconds"], 6, a)
    z = predictors(a, paths)
    q = forecast(z, predict(get(OUT / "fits/2026.json"), z))
    b = predict_direct(get(OUT / "b-fits/2026.json"), z)
    clocks = {}
    for live, keys, cal, pred in [
        (q, SCREENS, "cal", "pred"),
        (b, ["nonlinear", "ridge"], "previous", "direct"),
    ]:
        history = pd.concat([table([2026], cal), table([2026], pred)], ignore_index=True)
        if not history.date.is_monotonic_increasing:
            raise ValueError("Unordered clock")
        for k in keys:
            gross = screen(history, k) if k in SCREENS else history[k]
            peak = (gross - COST).groupby([history.date, history.window]).max()
            live[k + "_limit"], clocks[k] = cutoffs(live, peak)
    result = {k: route(q, paths, k, "normal") for k in (*SCREENS, "first")}
    for key in ("nonlinear", "ridge"):
        result[key] = route(
            q.assign(rule=b[key], rule_limit=b[key + "_limit"]), paths, "rule", "normal"
        )
    market, coverage = marks()
    lookup(market, z, "s", "mark")
    lookup(market, z, "trigger", "trigger_mark")
    dates = sessions(coverage["first"], coverage["last"])
    accounts = {}
    for name, trades in result.items():
        v = fills(trades)
        counts = v.groupby("date").size().reindex(dates, fill_value=0)
        if counts.max() > 3 or counts.sum() != len(v):
            raise ValueError("Daily counts")
        accounts[name] = dict(
            valuation=compare(trades, market),
            risk=risk_check(v, market),
            active=int((counts > 0).sum()),
            methods=v.method.value_counts().to_dict(),
        )
    return dict(
        coverage=coverage,
        history=clocks,
        days=len(dates),
        signals=len(q),
        families=q.family.value_counts().to_dict(),
        accounts=accounts,
    )


if __name__ == "__main__":
    dump(OUT / "seconds.json", run())
