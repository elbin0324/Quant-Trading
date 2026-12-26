"""SPY minute archive to exchange sessions. All timestamps are NY minute starts."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

COLS = ["open", "high", "low", "close", "volume"]
LEVEL_KEYS = ("sma20", "sma50", "sma200", "premarket_high", "premarket_low")
PINS = {
    "spy.csv.gz": "371ed38b698322bd0119f2de34a984da524145b356c4dc8578dedc4db9406dc8",
    "spy-2026.csv.gz": "efddd387aac5bcff94c2fdfc48c48012666dac1975b2567dd5d5fdfc0d9d2bb1",
    "FRD.zip": "8bfce570726dd93f8e1dcc0c9239532ea13b88350a23eb78ff6932693021171a",
}


def digest(file):
    with open(file, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read(archive, frd):
    frames = []
    for name in PINS:
        file = archive / name if name != "FRD.zip" else frd
        if digest(file) != PINS[name]:
            raise ValueError(f"frozen archive changed: {file}")
        if name == "FRD.zip":
            with zipfile.ZipFile(file) as z, z.open("SPY_1min_sample.csv") as f:
                x = pd.read_csv(f)
                frames.append(x.loc[x.timestamp >= "2026-12-14"])
        else:
            for part in pd.read_csv(file, chunksize=200_000):
                t = part.timestamp
                subset = part[
                    (t >= "2009-01-01")
                    & (t < "2026-12-14")
                    & (t.str.slice(11, 16).between("08:30", "15:59"))
                ]
                if len(subset):
                    frames.append(subset.copy())
    df = pd.concat(frames, ignore_index=True)
    df.index = pd.to_datetime(df.pop("timestamp"), format="%Y-%m-%d %H:%M:%S")
    df = df.between_time("08:30", "16:00", inclusive="left")
    if df.index.second.any():
        raise ValueError("not minute starts")
    exact = df.reset_index().drop_duplicates().set_index("timestamp").sort_index()
    if not exact.index.is_unique:
        raise ValueError("conflicting duplicate bars")
    return exact, df.index[df.index.duplicated()]


def clean(arr):
    o, h, lo, c, v = np.moveaxis(arr, -1, 0)
    return (
        np.isfinite(arr).all(-1)
        & (lo > 0)
        & (lo <= np.minimum(o, c))
        & (np.maximum(o, c) <= h)
        & (v > 0)
        & (v == np.floor(v))
    )


def prepare(df):
    cal = xc.get_calendar("XNYS", start="2009-01-01", end="2026-12-18")
    s = cal.schedule.loc["2009-01-01":"2026-12-18"]
    starts = s.open.dt.tz_convert("America/New_York").dt.tz_localize(None)
    if not starts.dt.strftime("%H:%M").eq("09:30").all():
        raise ValueError("unexpected open")
    lengths = ((s.close - s.open).dt.total_seconds() / 60).to_numpy(int)
    if not np.isin(lengths, [210, 390]).all():
        raise ValueError("unexpected session length")
    base = starts.to_numpy("datetime64[m]")[:, None]
    grid = (base + np.arange(-60, 390).astype("timedelta64[m]")).ravel()
    mat = df[COLS].reindex(grid).to_numpy(dtype=float).reshape(len(s), 450, 5)
    pre = mat[:, :60]
    bars = mat[:, 60:].copy()
    ok = clean(bars)
    regular = np.arange(390) < lengths[:, None]
    miss = regular & ~ok
    count = (ok & regular).sum(1)
    full = lengths == 390
    keep = full & (count != 0)
    if np.any(keep & (~ok[:, -1])):
        raise ValueError(s.index[keep & (~ok[:, -1])])
    for d, i in zip(*np.where(miss & keep[:, None])):
        # causal flat placeholders are NEVER executable marks
        bars[d, i, :4] = bars[d, i - 1, 3] if i else bars[d - 1, lengths[d - 1] - 1, 3]
        if not np.isfinite(bars[d, i, 0]):
            raise ValueError("missing prior mark")
        bars[d, i, 4] = 0.0
    date = s.index.strftime("%Y%m%d").astype("int32").to_numpy(dtype=np.int32)
    out = dict(dates=date[keep], bars=bars[keep], valid=ok[keep])
    # Daily close history includes known early closes, never forward-fills an absent day.
    daily = pd.Series(bars[np.arange(len(s)), lengths - 1, 3])
    for w in (20, 50, 200):
        out[f"sma{w}"] = daily.shift().rolling(w, min_periods=w).mean().to_numpy()[keep]
    out["prev"] = daily.shift().to_numpy()[keep]
    out["prev5"] = daily.shift(6).to_numpy()[keep]
    out["prev20"] = daily.shift(21).to_numpy()[keep]
    prv = clean(pre)
    is_pre = prv.all(axis=1)
    out["premarket_high"] = np.where(is_pre, pre[:, :, 1].max(1), np.nan)[keep]
    out["premarket_low"] = np.where(is_pre, pre[:, :, 2].min(1), np.nan)[keep]
    issue = np.where(
        full, np.where(count == 0, "absent", np.where(miss.any(1), "gap", "full")), "early"
    )
    quality = pd.DataFrame(
        dict(
            date=date,
            scheduled=lengths,
            observed=count,
            first_missing=np.where(miss.any(1), miss.argmax(1), -1),
            preminutes=prv.sum(1),
            kind=issue,
        )
    )
    return out, quality


def load(file):
    with np.load(file, allow_pickle=False) as f:
        return {name: f[name] for name in f}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--frd", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    df, dup = read(args.archive, args.frd or args.archive / "FRD.zip")
    data, quality = prepare(df)
    quality["repeats"] = (
        quality.date.map(pd.Index(dup.strftime("%Y%m%d").astype(int)).value_counts())
        .fillna(0)
        .astype(int)
    )
    quality.to_csv(args.out / "coverage.csv", index=False)
    np.savez(args.out / "all.npz", **data)
    n = (data["dates"] < 20250101).sum()
    np.savez(args.out / "dev.npz", **{k: v[:n] for k, v in data.items()})
    print(quality.groupby([quality.date // 10000, "kind"]).size().unstack().fillna(0).astype(int))
    print(quality.loc[quality.kind.eq("gap")].to_string(index=False))
    print("dates, dev, first, end:", len(data["dates"]), n, data["dates"][0], data["dates"][-1])
    print(
        "pre by year",
        quality[quality.kind.eq("full")]
        .groupby(quality.date // 10000)
        .preminutes.apply(lambda x: (x == 60).mean()),
    )
    audit = {
        "inputs": PINS,
        "calendar": xc.__version__,
        "first": int(data["dates"][0]),
        "last": int(data["dates"][-1]),
        "length": len(data["dates"]),
        "arrays": {k: hashlib.sha256(v.tobytes()).hexdigest() for k, v in data.items()},
    }
    (args.out / "tape.json").write_text(json.dumps(audit, indent=2) + "\n")


if __name__ == "__main__":
    main()
