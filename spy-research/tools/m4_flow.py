"""Validate and extract one-minute NQ flow. Keep these research exports private."""

import argparse
import hashlib
from pathlib import Path
from urllib.request import urlretrieve

import duckdb
import numpy as np
import pandas as pd

ROOT = "https://raw.githubusercontent.com/AllenHegmann999/nq-futures-stats-research/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/research/data/"
DIGEST = {
    "dev": "c29fc26942ead303feb506f329aca29368d23c1f59882e5a03da834eecfbd1a2",
    "oot": "1789a7dd72e2451d06e94a47749e4723246c57f4878075fbed6a70f427799c9c",
}


def run(source, dest, fetch):
    source.mkdir(exist_ok=True, parents=True)
    files = []
    for name, digest in DIGEST.items():
        path = source / f"nq_{name}.parquet"
        if fetch and not path.exists():
            urlretrieve(ROOT + f"nq_1min_2020_2026_{name}.parquet", path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Unexpected file")
        files.append(str(path))
    con = duckdb.connect(config={"threads": 1})
    df = con.execute(
        """SELECT epoch(ts)::BIGINT AS utc, open,close, volume,buy_vol,sell_vol,
                      delta,trades,(src='nt')::INT as estimated FROM read_parquet(?) ORDER BY ts""",
        [files],
    ).df()
    if df.isna().any().any() or (df["utc"] % 60 != 0).any() or df["utc"].duplicated().any():
        raise ValueError("Bad minute")
    if (
        (df.volume <= 0)
        | (df.buy_vol + df.sell_vol > df.volume)
        | (df.delta != df.buy_vol - df.sell_vol)
    ).any():
        raise ValueError("Bad split")
    local = (
        pd.to_datetime(df.pop("utc"), unit="s", utc=True)
        .dt.tz_convert("America/New_York")
        .dt.tz_localize(None)
    )
    offset = local + pd.Timedelta(hours=6)
    df.insert(0, "minute", offset.dt.hour.astype("int32") * 60 + offset.dt.minute)
    dest.mkdir(exist_ok=False, parents=True)
    total = 0
    for day, part in df.groupby(offset.dt.floor("D")):
        if day.weekday() >= 5:
            continue
        a = part[part.minute < 1380].to_numpy(float)
        if len(a):
            if np.any(np.diff(a[:, 0]) <= 0):
                raise ValueError("Duplicate local minute")
            np.save(dest / (day.date().isoformat() + ".npy"), a, allow_pickle=False)
            total += len(a)
    print(total, "observations across", len(list(dest.glob("*.npy"))), "sessions")


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("source", type=Path)
    cmd.add_argument("--dest", type=Path, default=Path("data/m4flow"))
    cmd.add_argument("--fetch", action="store_true")
    args = cmd.parse_args()
    run(args.source, args.dest, args.fetch)
