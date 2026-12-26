"""Fit one historical market prior per year and retain original Model 13 offer order."""

from pathlib import Path

import pandas as pd

from quant import m13_prior
from quant.m5_panel import dump
from quant.m13_account import ID, ordered
from quant.m13_grid import FEATURES, KEY
from tools import m13_build, m13_grid

OUT = Path("artifacts/model13")


def annual(offers, grid, inputs):
    """Attach contemporaneous market inputs, preserving simultaneous triggers."""
    base = offers[[*ID, "best_side", "p_follow"]].reset_index(drop=True)
    if (
        base.empty
        or base.duplicated(ID).any()
        or not base.date.is_monotonic_increasing
        or len(base.drop_duplicates(KEY)) != len(inputs)
    ):
        raise ValueError("Unexpected event coverage or order")
    events = base.merge(inputs[[*KEY, *FEATURES]], how="left", on=KEY, validate="many_to_one")
    if not events[ID].equals(base[ID]) or events[list(FEATURES)].isna().any().any():
        raise ValueError("Market inputs do not align with the historical offers")
    scores, records = [], {}
    for year, test in events.groupby(events.date.str[:4]):
        cutoff = f"{int(year) - 1}-10-01"
        record = m13_prior.fit(grid.loc[grid.date < cutoff], year=int(year))
        records[year] = dict(record, scored=len(test))
        scores.append(m13_prior.predict(test, record))
    all_scores = pd.concat(scores, verify_integrity=True)
    if not all_scores.index.equals(base.index):
        raise ValueError("Out-of-order annual forecasts")
    return pd.concat([base[ID], all_scores], axis=1), records


def run():
    offers = ordered(m13_build.load(["main"]))
    result, records = annual(offers, m13_grid.load("grid"), m13_grid.load("event_prior"))
    dump(OUT / "prior-fits.json", records)
    result.to_csv(
        OUT / "prior.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
    )


if __name__ == "__main__":
    run()
