"""Fit Model 11 and 12 on historical years only, with a separate seconds tape for scoring."""

from time import monotonic

import pandas as pd

from quant.m5_panel import dump, write_table
from quant.m12_learn import fit_predict
from tools.m12_build import STORE, YEARS, load


def fit():
    start = monotonic()
    frame, extra = load(YEARS), load(["seconds"])
    print("Loaded", frame.shape, extra.shape, flush=True)
    pred, audit = fit_predict(frame, extra=extra)
    if not all(f["trained"] for f in audit["fits"]):
        raise RuntimeError("Training history too short")
    for name, rows, scores in (
        ("main", frame, pred.iloc[: len(frame)]),
        ("extra", extra, pred.iloc[len(frame) :]),
    ):
        if not rows.index.equals(scores.index):
            raise ValueError("Score alignment")
        joined = pd.concat([rows, scores], axis=1, verify_integrity=True)
        out = joined[joined.date >= "2021"]
        if (
            out[["p_long", "p_short"]].isna().any().any()
            or out.p_wait.isna().ne(out.stage.eq(1)).any()
        ):
            raise ValueError("Missing predictions")
        write_table(STORE / (name + ".parquet"), out)
        print(name, len(out), round(monotonic() - start, 1), flush=True)
    dump(STORE / "fits.json", audit)


if __name__ == "__main__":
    fit()
