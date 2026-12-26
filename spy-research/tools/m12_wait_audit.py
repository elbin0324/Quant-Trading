"""Reproduce the initial recheck choices and count support for the primary wait fits."""

from pathlib import Path

import numpy as np

from quant.m5_panel import dump
from quant.m12_boost import seed_record
from quant.m12_learn import CAP, fit_predict
from tools.m12_build import STORE, load

DEST = Path("artifacts/model12/seed.json")


def audit():
    import duckdb

    panel = load(["2020"])
    forecast, _ = fit_predict(panel, workers=1)
    result = seed_record(panel, forecast, cap=CAP)
    chosen = forecast.trade_side.ne(0)
    result["selection"] = [
        dict(date=day, side=int(side), forecast=float(long if side == 1 else short))
        for day, side, long, short in zip(
            panel.date[chosen],
            forecast.trade_side[chosen],
            forecast.p_long[chosen],
            forecast.p_short[chosen],
            strict=True,
        )
    ]
    with duckdb.connect(config={"threads": 1}) as conn:
        table = conn.read_parquet(str(STORE / "main.parquet"))
        history = table.project(
            "date,stage,p_wait,wait,wait_n,trade_side,n_long_net,n_short_net"
        ).df()

    known = result["parents"] - result["unresolved"]
    nonzero = result["nonzero"]
    result["annual"] = annual = {}
    for year, rows in history.groupby(history.date.str[:4], sort=True):
        parents = rows.loc[rows.stage == 0]
        if not parents.wait_n.eq(known).all():
            raise ValueError("Earlier rechecks do not explain waiting sample size")
        later = rows.loc[(rows.stage == 1) & (rows.trade_side != 0)]
        net = np.where(later.trade_side == 1, later.n_long_net, later.n_short_net)
        completed = np.isfinite(net) & (net != 0)
        annual[year] = dict(
            n=known,
            nonzero=nonzero,
            parents=len(parents),
            wait=int(parents.wait.sum()),
            max_wait=float(parents.p_wait.max()),
            later_selected=len(later),
            later_nonzero=int(completed.sum()),
        )
        known += len(parents) - int(np.isnan(net).sum())
        nonzero += int(completed.sum())
    return result


if __name__ == "__main__":
    dump(DEST, audit())
