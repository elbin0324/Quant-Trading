"""Observed Thinkorswim prices at irregular ~3-second intervals, never executable quotes."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .tape import load


def build(files, dates):
    # m3_context verifies every timestamp in m2 against its original before writing m3aux.
    offsets = [0]
    clocks = []
    prices = []
    h = hashlib.sha256()
    audit = []
    for day in dates:
        ymd = str(day)
        file = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}.npy"
        a = files / "m2" / file
        b = files / "m3aux" / file
        if not (a.exists() and b.exists()):
            offsets.append(offsets[-1])
            continue
        ts = np.load(a, allow_pickle=False)[:, 0]
        px = np.load(b, allow_pickle=False)[:, 1]
        if len(ts) != len(px) or not np.all(ts == np.floor(ts)) or np.any(np.diff(ts) <= 0):
            raise ValueError("timestamp mismatch: " + file)
        chosen = (ts >= 55800) & (ts < 79200) & np.isfinite(px) & (px > 0)
        if not chosen.any():
            offsets.append(offsets[-1])
            continue
        sec = ts[chosen].astype(np.int32) - 55800
        price = px[chosen].astype(np.float64)
        offsets.append(offsets[-1] + len(sec))
        clocks.append(sec)
        prices.append(price)
        h.update(file.encode())
        h.update(sec.tobytes())
        h.update(price.tobytes())
        gaps = np.diff(np.r_[0, sec, 23400])
        changes = np.flatnonzero(np.r_[True, np.diff(price) != 0])
        age = (
            sec
            - sec[
                np.maximum.accumulate(
                    np.where(np.r_[True, np.diff(price) != 0], np.arange(len(sec)), 0)
                )
            ]
        )
        audit.append(
            dict(
                date=day,
                marks=len(sec),
                first=sec[0],
                last=sec[-1],
                changes=len(changes) - 1,
                longest_gap_s=gaps.max(),
                gaps_over_6s=(gaps > 6).sum(),
                stale60s=(age >= 60).sum(),
            )
        )
    if not clocks:
        raise ValueError("No paired SPY archives. See m2-tape and m3-run.")
    result = dict(
        offset=np.array(offsets, dtype=np.int64),
        sec=np.concatenate(clocks),
        price=np.concatenate(prices),
    )
    return result, pd.DataFrame(audit), h.hexdigest()


def subset(samples, n):
    end = int(samples["offset"][n])
    return dict(
        offset=samples["offset"][: n + 1], sec=samples["sec"][:end], price=samples["price"][:end]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("data", type=Path)
    args = p.parse_args()
    dates = load(args.data / "all.npz")["dates"]
    samples, audit, sig = build(args.archive, dates)
    print(
        audit.groupby(audit.date // 10000).agg(
            {
                "date": "size",
                "marks": "sum",
                "changes": "sum",
                "gaps_over_6s": "sum",
                "stale60s": "sum",
            }
        )
    )
    print(sig, audit.marks.sum())
    audit.to_csv(args.data / "samples.csv", index=False)
    (args.data / "samples.json").write_text(
        json.dumps({"sha256": sig, "dates": len(audit), "marks": int(audit.marks.sum())}, indent=2)
        + "\n"
    )
    np.savez(args.data / "samples.npz", **samples)
    np.savez(args.data / "devsamples.npz", **subset(samples, int((dates < 20250101).sum())))
