"""Annual fits and independent fourth-quarter threshold initialization."""

import argparse
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

from quant.m5_panel import dump, write_table
from quant.m6_study import get
from quant.m8_learn import fit, limits, predict
from quant.m8_options import features
from tools.m8_panel import ROOT, load

OUT = Path("artifacts/model8")


def predictors(a):
    allowed = {"s", "trigger", "plan", "date", "d", "atr", "trigger_mark", "mark", "price"}
    return a[[k for k in a if k.startswith(("x_", "r_", "m_", "z_")) or k in allowed]]


def train(years):
    if max(years) > 2023:
        from tools.m8_study import check

        check()
    a = load(range(2020, max(years) + 1))
    opt = features(predictors(a))
    with threadpool_limits(1):
        for yr in years:
            start, j = a.date.searchsorted([f"{yr - 1}-10-01", str(yr + 1)])
            path = OUT / "fits" / f"{yr}.json"
            model = fit(a.iloc[:start], opt.iloc[:start], yr)
            dump(path, model)
            x = predictors(a.iloc[start:j])
            o = opt.iloc[start:j]
            screen = predict(get(path), x, o)
            limit = limits(screen, yr)
            earlier = screen[screen.date < str(yr)].assign(year=yr)
            # Neither future fields nor any outcome can change a prediction.
            k = int(len(screen) * 0.62)
            subset = predict(get(path), x.iloc[:k], o.iloc[:k])
            pd.testing.assert_frame_equal(screen.iloc[:k], subset, atol=1e-10, rtol=0)
            write_table(ROOT / f"{yr}-pred.parquet", limit)
            write_table(ROOT / f"{yr}-cal.parquet", earlier)
            print(yr, model["n"], len(earlier), len(limit), int(limit.o_known.sum()), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", type=int, choices=range(2021, 2027), nargs="+", required=True)
    train(cli.parse_args().years)
