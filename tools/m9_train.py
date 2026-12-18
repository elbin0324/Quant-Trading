"""Annual conditional exit forecasts. Only lagged signals can initialize a screen."""

import argparse
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from quant.m5_panel import dump, write_table
from quant.m6_study import get
from quant.m9_account import forecast, limits
from quant.m9_learn import fit, predict
from tools.m9_events import ROOT, load
from tools.m9_paths import load_paths

OUT = Path("artifacts/model9")


def predictors(panel, paths):
    stop = paths["stop"]
    if not panel.index.equals(stop.index) or "gross" in panel:
        raise ValueError("Unexpected predictors")
    return panel.assign(
        struct_pts=stop.stop_pts, struct_capped=stop.clipped.astype(int), anchor=stop.anchor
    )


def train(years):
    if max(years) > 2023:
        from tools.m9_study import check

        check()
    years_all = range(2020, max(years) + 1)
    a = load(years_all)
    paths = load_paths(years_all, 6, a)
    a = predictors(a, paths)
    with threadpool_limits(1):
        for yr in years:
            lo, hi = a.date.searchsorted([f"{yr - 1}-10-01", str(yr + 1)])
            model = fit(a.iloc[:lo], {k: v.iloc[:lo] for k, v in paths.items()})
            if model["year"] != yr or model["input_n"] != lo:
                raise ValueError("Cutoff drift")
            name = OUT / "fits" / f"{yr}.json"
            dump(name, model)
            model = get(name)
            b = a.iloc[lo:hi]
            raw = predict(model, b)
            small = b.iloc[: int(len(b) * 0.6)]
            np.testing.assert_allclose(
                raw.iloc[: len(small)], predict(model, small), rtol=0, atol=1e-10
            )
            q = forecast(b, raw)
            live = limits(q, yr)
            cal = q[q.date < str(yr)].assign(year=yr)
            write_table(ROOT / f"{yr}-pred.parquet", live)
            write_table(ROOT / f"{yr}-cal.parquet", cal)
            print(yr, model["n"], len(cal), len(live), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", required=True, type=int, choices=range(2021, 2027))
    train(cli.parse_args().years)
