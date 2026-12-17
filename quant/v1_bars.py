"""Build a private, regular-hours SPY extension from the snapshots in docs/v1-bars.md."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

FIELDS = ["open", "high", "low", "close", "volume"]
ET = "America/New_York"
MASSIVE = {
    "SPY_2026-09-05_2026-10-02_f77a4a1a1970855d.json.gz": "f77a4a1a1970855d2d6bf611e8ad32d89ff6d7895fefe03a69fe66119406ec49",
    "SPY_2026-10-03_2026-10-30_bdbc5f24b5ad3326.json.gz": "bdbc5f24b5ad3326e61299d45c8a768a2c9936f9282969c175e439e655385fbd",
}
SNAPSHOTS = {
    **MASSIVE,
    "alpaca.parquet": "7b98930b2687ee8526bc110ed7bd33e3d3442a964e14f6258ad2b0633b57ed91",
    "marilux.csv": "bc55fe373702e721c81ed8c48a09e903e2aaa258ae2427dffebbccff4c10faca",
    "firstratedata.csv": "726e2ace7d044a877ce670a9d473742b706fc01e2d4bcdfaccf5f91ed82a8fca",
    "yahoo.json": "6f01271b256b9128fa959ec7e7d7bca0874581b115702ff4d453ffd07c3d5630",
}


def regular(frame, start, end):
    """Require exactly one valid OHLCV record at every scheduled minute start."""
    minutes = xc.get_calendar("XNYS").sessions_minutes(start, end).tz_convert(ET).tz_localize(None)
    bars = frame.loc[frame.index.isin(minutes), FIELDS].sort_index()
    if not bars.index.equals(minutes):
        raise ValueError(f"missing or duplicate scheduled minutes in {start} through {end}")
    if (
        not np.isfinite(bars).all().all()
        or (bars <= 0).any().any()
        or (bars.volume % 1 != 0).any()
        or (bars.low > bars[["open", "close"]].min(axis=1)).any()
        or (bars.high < bars[["open", "close"]].max(axis=1)).any()
    ):
        raise ValueError(f"invalid OHLCV in {start} through {end}")
    return bars.astype({"volume": "int64"})


def _massive(path):
    with gzip.open(path) as stream:
        data = json.load(stream)
    if data["ticker"] != "SPY" or data["adjusted"] or not data["complete"]:
        raise ValueError(f"unexpected Massive metadata in {path}")
    frame = pd.DataFrame(data["bars"])
    utc = pd.to_datetime(frame["t"], unit="ms", utc=True)
    frame.index = utc.dt.tz_convert(ET).dt.tz_localize(None)
    # Massive includes fractional shares. Marilux uses the nearest whole share.
    frame["volume"] = frame["v"].round()
    return frame.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close"})


def build(source: Path, output: Path):
    import duckdb  # Only needed to convert the original Parquet export.

    for name, digest in SNAPSHOTS.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"unexpected source snapshot {name}")
    frame = duckdb.read_parquet(str(source / "alpaca.parquet")).df().set_index("timestamp")
    frame.index = frame.index.tz_convert(ET).tz_localize(None).as_unit("ns")
    massive = pd.concat([_massive(source / name) for name in MASSIVE])
    marilux = pd.read_csv(source / "marilux.csv", parse_dates=[0], index_col=0)
    first_rate = pd.read_csv(source / "firstratedata.csv", parse_dates=[0], index_col=0)
    chart = json.loads((source / "yahoo.json").read_bytes())["chart"]["result"][0]
    utc = pd.to_datetime(chart["timestamp"], unit="s", utc=True)
    yahoo = pd.DataFrame(
        chart["indicators"]["quote"][0], index=utc.tz_convert(ET).tz_localize(None)
    )
    bars = pd.concat(
        [
            regular(frame, "2026-04-10", "2026-09-30"),
            regular(massive, "2026-10-01", "2026-10-30"),
            regular(marilux, "2026-11-02", "2026-11-30"),
            regular(first_rate, "2026-12-01", "2026-12-11"),
            regular(yahoo.round(4), "2026-12-14", "2026-12-16"),
        ]
    )
    content = bars.to_csv(
        index_label="timestamp",
        date_format='"%Y-%m-%d %H:%M:%S"',
        lineterminator="\n",
        quoting=csv.QUOTE_NONE,
    )
    output.write_bytes(gzip.compress(content.encode(), mtime=0))
    return len(bars)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(build(args.source, args.output), "regular-session bars")
