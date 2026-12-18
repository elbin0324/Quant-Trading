"""Isolate annual weights from the following quarter and evaluation year."""

import argparse
from concurrent.futures import ProcessPoolExecutor

from threadpoolctl import threadpool_limits

from quant.m5_panel import dump, write_table
from quant.m6_study import get
from quant.m7_learn import apply_limits, fit, predict
from tools.m7_panel import OUT, ROOT, load


def train(year):
    a = load(range(2020, year + 1))
    i = a.date.searchsorted(f"{year - 1}-10-01")
    with threadpool_limits(limits=1):
        model = fit(a.iloc[:i], year)
        path = OUT / "fits" / f"{year}.json"
        dump(path, model)
        signals = a.iloc[i:].filter(regex="^([xrmz]_|date$|s$|trigger$|plan$)")
        pred = predict(get(path), signals)
    result = apply_limits(pred, year)
    write_table(ROOT / f"{year}-pred.parquet", result)
    write_table(ROOT / f"{year}-cal.parquet", pred[pred.date < str(year)])
    return year, model["n"], len(result), len(pred) - len(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", type=int, required=True)
    args = cli.parse_args()
    if max(args.years) > 2023:
        from tools.m7_study import check

        check()
    with ProcessPoolExecutor(2) as pool:
        for r in pool.map(train, args.years):
            print(r, flush=True)
