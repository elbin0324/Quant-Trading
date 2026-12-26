"""Archive quality and replay stress. The original feed remains the reference."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .tape import COLS, digest, load, prepare, read


def rebuild(archive, folder):
    """Use alternate trade bars from 2023-01-03 until sources converge. Keep premarket sources."""
    import duckdb

    from quant.v1_bars import SNAPSHOTS

    src = archive / "spy-2026-sources" / "alpaca.parquet"
    if digest(src) != SNAPSHOTS["alpaca.parquet"]:
        raise ValueError("unexpected SPY source")
    frame = duckdb.read_parquet(str(src)).df().set_index("timestamp")
    frame.index = frame.index.tz_convert("America/New_York").tz_localize(None).as_unit("ns")
    frame = frame.loc[:"2026-04-09", COLS].between_time("09:30", "16:00", inclusive="left")
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("alternate timestamps")
    primary = load(folder / "all.npz")
    df, _ = read(archive, folder / "FRD.zip")
    preserve = (
        (df.index < "2023-01-03")
        | (df.index >= "2026-04-10")
        | (df.index.hour * 60 + df.index.minute < 570)
    )
    fresh = pd.concat([df.loc[preserve], frame]).sort_index()
    try:
        alt, quality = prepare(fresh)
    except ValueError as err:
        raise RuntimeError(f"alternate minute quality: {err}") from err
    if not np.array_equal(alt["dates"], primary["dates"]):
        raise ValueError("unpaired dates")
    mask = (alt["dates"] >= 20230103) & (alt["dates"] <= 20260409)
    r = primary["bars"][mask]
    a = alt["bars"][mask]
    valid = primary["valid"][mask] & alt["valid"][mask]
    delta = np.abs(r - a)
    summary = {}
    for k, col in enumerate(COLS):
        x = delta[:, :, k][valid]
        summary[col] = dict(
            exact=int((x == 0).sum()),
            n=len(x),
            largest=float(x.max()),
            typical=float(np.median(x)),
            over_cent=int((x >= 0.00999999).sum()),
        )
    summary["high_low_over_1usd"] = int(((delta[:, :, 1:3].max(2) >= 1 - 1e-9) & valid).sum())
    summary["sessions"] = int(mask.sum())
    summary["incomplete_sessions"] = int((~valid.all(1)).sum())
    summary["sha256"] = digest(src)
    print(summary)
    quality.to_csv(folder / "alternate_days.csv", index=False)
    (folder / "alternate_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    np.savez(folder / "alternate.npz", **alt)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("folder", type=Path)
    x = p.parse_args()
    rebuild(x.archive, x.folder)
