"""Convert the pinned annual ES bars and compare against dated contracts and TOS."""

import argparse
import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

FIELDS = ["open", "high", "low", "close", "volume"]
ZONE = "America/New_York"


def local_minutes(utc):
    """Translate instants before assigning the 18:00 Eastern session date."""
    eastern = utc.dt.tz_convert(ZONE).dt.tz_localize(None)
    if utc.isna().any() or not utc.eq(utc.dt.floor("min")).all():
        raise ValueError("missing or sub-minute bar time")
    return eastern


def validate(bars):
    p = bars[FIELDS[:4]].to_numpy()
    v = bars.volume.to_numpy()
    if not (
        np.isfinite(p).all()
        and (p > 0).all()
        and (p * 4 % 1 == 0).all()
        and (p[:, 1] == p.max(axis=1)).all()
        and (p[:, 2] == p.min(axis=1)).all()
        and np.isfinite(v).all()
        and (v > 0).all()
        and (v % 1 == 0).all()
    ):
        raise ValueError("invalid ES prices or volume")


def annual_bars(folder):
    """Read the raw UTC strings without using the operating system time zone."""
    pieces, digest = [], hashlib.sha256()
    with duckdb.connect() as db:
        for year in range(2019, 2027):
            path = folder / f"es_1min_{year}.parquet"
            digest.update(path.read_bytes())
            bars = db.execute(
                """
                SELECT strptime(Date || ' ' || Time, '%Y-%m-%d %H:%M:%S') AS utc,
                       Open AS open, High AS high, Low AS low, Close AS close, Volume AS volume
                FROM read_parquet(?) ORDER BY utc
                """,
                [str(path)],
            ).df()
            if bars.empty or not bars.utc.dt.year.eq(year).all():
                raise ValueError(f"wrong or missing UTC year in {path}")
            pieces.append(bars)
    bars = pd.concat(pieces, ignore_index=True)
    validate(bars)
    bars.index = local_minutes(bars.pop("utc").dt.tz_localize("UTC"))
    if not bars.index.is_unique or not bars.index.is_monotonic_increasing:
        raise ValueError("duplicate or unordered Eastern minute")
    # The Sunday reopening belongs to Monday. Drop any observations in the daily break.
    inside = (bars.index.hour != 17) & ((bars.index + pd.Timedelta(hours=6)).dayofweek < 5)
    return bars[inside], {
        "rows": len(bars),
        "outside": int((~inside).sum()),
        "concatenated_sha256": digest.hexdigest(),
    }


def convert(bars, out):
    out.mkdir(parents=True, exist_ok=False)
    shifted = bars.index + pd.Timedelta(hours=6)
    minute = shifted.hour * 60 + shifted.minute
    matrix = np.column_stack((minute, bars[FIELDS].to_numpy(dtype=np.float64)))
    days, starts, sizes = np.unique(shifted.normalize(), return_index=True, return_counts=True)
    for day, start, size in zip(days, starts, sizes, strict=True):
        path = out / f"{str(day)[:10]}.npy"
        np.save(path, matrix[start : start + size], allow_pickle=False)
    return {
        "sessions": len(days),
        "written": len(matrix),
        "full_1380": int((sizes == 1380).sum()),
        "first": str(bars.index[0]),
        "last": str(bars.index[-1]),
    }


def dated_bars(source):
    """Volume rank all ES outrights on the preceding observed session, including ETH."""
    raw = pd.read_csv(source)
    bars = raw.loc[raw.symbol.str.fullmatch(r"ES[HMUZ][0-9]", na=False)].copy()
    validate(bars)
    bars.index = local_minutes(pd.to_datetime(bars.ts_event, utc=True))
    if (
        bars.empty
        or not bars.rtype.eq(33).all()
        or not bars.publisher.eq(1).all()
        or not bars.instrument.gt(0).all()
        or not bars.index.is_monotonic_increasing
        or bars.duplicated(["ts_event", "symbol"]).any()
        or bars.groupby("symbol").instrument.nunique().ne(1).any()
        or (bars.index.hour == 17).any()
    ):
        raise ValueError("unexpected dated ES schema, symbol, or clock")
    bars["session"] = (bars.index + pd.Timedelta(hours=6)).normalize()
    if (bars.session.dt.dayofweek >= 5).any():
        raise ValueError("weekend session")
    totals = bars.groupby(["session", "symbol"]).volume.sum().unstack().sort_index(axis=1)
    previous = totals.idxmax(axis=1).shift(1)
    selected = bars[bars.symbol.eq(bars.session.map(previous))]
    if not selected.index.is_unique:
        raise ValueError("multiple selected bars for one minute")
    return selected[["close", "volume"]], {
        "rows": len(raw),
        "outrights": len(bars),
        "selected": len(selected),
        "contracts": int(selected.symbol.nunique()),
        "sessions": int(selected.session.nunique()),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }


def historical_bars(folder):
    """The 2019 dated selection made separately by tools.m3_sources."""
    frames = []
    for path in sorted(folder.glob("2019-??-??.npy")):
        block = np.load(path, allow_pickle=False)
        start = pd.Timestamp(path.stem) - pd.Timedelta(hours=6)
        stamp = start + pd.to_timedelta(block[:, 0], unit="min")
        frames.append(pd.DataFrame(block[:, 1:], columns=FIELDS, index=stamp))
    if not frames:
        raise ValueError("no 2019 sessions found")
    bars = pd.concat(frames, verify_integrity=True)
    validate(bars)
    return bars


def tos_minutes(data):
    """Compute guarded sums solely from already captured context and snapshot times."""
    frames = []
    for path in sorted((data / "m2").glob("????-??-??.npy")):
        tape = np.load(path, allow_pickle=False)
        aux = np.load(data / "m3aux" / path.name, allow_pickle=False)
        t, v = tape[:, 0], aux[:, 0]
        if len(t) != len(v) or not (np.diff(t) > 0).all():
            raise ValueError(f"unaligned context for {path.name}")
        # Count only within-minute gaps. Check the two boundary distances separately.
        minute, start, count = np.unique(t.astype(int) // 60, return_index=True, return_counts=True)
        last = start + count - 1
        gaps = np.diff(t, prepend=0)
        gaps[start] = t[start] % 60
        total = np.add.reduceat(v, start)
        good = (
            (count >= 18)
            & (np.maximum.reduceat(gaps, start) <= 6)
            & (60 - t[last] % 60 <= 6)
            & (np.minimum.reduceat(v, start) >= 0)
            & (np.maximum.reduceat(v, start) < 50_000)
            & (total > 0)
        )
        stamp = (
            pd.Timestamp(path.stem) - pd.Timedelta(hours=6) + pd.to_timedelta(minute, unit="min")
        )
        frames.append(
            pd.DataFrame(
                {"close": tape[last, 1], "volume": np.where(good, total, np.nan)}, index=stamp
            )
        )
    if not frames:
        raise ValueError("no Model 2 sessions found")
    return pd.concat(frames, verify_integrity=True)


def errors(pair):
    delta = (pair.other - pair.volume).abs()
    return {
        "minutes_or_blocks": len(pair),
        "volume_corr": float(pair.other.corr(pair.volume)),
        "median_abs_relative": float((delta / pair.volume).median()),
        "p95_abs_relative": float((delta / pair.volume).quantile(0.95)),
        "weighted_abs_relative": float(delta.sum() / pair.volume.sum()),
    }


def compare(base, other):
    """Join exact local minute labels. A five-minute total needs all five paired rows."""
    paired = base[["volume", "close"]].join(
        other.rename(columns={"volume": "other", "close": "price"}), how="inner"
    )
    if paired.empty:
        raise ValueError("no paired timestamps")
    distance = (paired.price - paired.close).abs()
    by_day = distance.groupby((paired.index + pd.Timedelta(hours=6)).normalize()).median()
    good = paired.dropna()
    close = good[(good.price - good.close).abs() < 5]
    blocks = close.groupby(close.index.floor("5min"))[["volume", "other"]]
    result = {
        "paired": len(paired),
        "close_equal": int((distance == 0).sum()),
        "volume_equal": int((good.other == good.volume).sum()),
        "session_median_difference_ge_5": [str(d.date()) for d in by_day[by_day >= 5].index],
        "valid": errors(good),
        "within_5_points": errors(close),
        "within_5_points_5min": errors(blocks.sum()[blocks.size().eq(5)]),
    }
    return result


def check_clock(bars, tos):
    """Vary the source minute on the same snapshots. Never shift the model input."""
    # Require all three reference labels to avoid comparing different samples.
    aligned = tos.copy()
    for lag in (-1, 0, 1):
        shifted = bars[["close", "volume"]].shift(-lag, freq="min")
        aligned = aligned.join(shifted.add_suffix(str(lag)), how="inner")
    aligned = aligned.dropna()
    return {
        lag: {
            "minutes": len(aligned),
            "close_equal": int((aligned.close == aligned[f"close{lag}"]).sum()),
            "within_tick": int(((aligned.close - aligned[f"close{lag}"]).abs() <= 0.25).sum()),
            "volume_corr": float(aligned.volume.corr(aligned[f"volume{lag}"])),
        }
        for lag in (-1, 0, 1)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annual", type=Path, help="directory of 2019–2026 ES parquet files")
    parser.add_argument("--out", type=Path, help="new directory for session matrices")
    parser.add_argument("--dated", type=Path, help="tednovak ES/MES ZIP for validation")
    parser.add_argument("--data", type=Path, help="root of m2/ and m3aux/ for snapshot checks")
    parser.add_argument("--history", type=Path, help="m3_2019/ directory from tools.m3_sources")
    args = parser.parse_args()
    bars, report = annual_bars(args.annual)
    if args.out:
        report.update(convert(bars, args.out))
    if args.dated:
        dated, report["dated"] = dated_bars(args.dated)
        report["annual_vs_dated"] = compare(dated, bars[["close", "volume"]])
    if args.history:
        report["annual_vs_2019"] = compare(historical_bars(args.history), bars[["close", "volume"]])
    if args.data:
        snapshots = tos_minutes(args.data)
        report["clock"] = check_clock(bars, snapshots)
        report["tos_vs_annual"] = compare(bars, snapshots)
        if args.dated:
            report["tos_vs_dated"] = compare(dated, snapshots)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
