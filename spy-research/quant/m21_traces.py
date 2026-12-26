"""Preserve a compact ES path relative to the decision for each approved clock.

These are historical sampled changes around simulated decisions. Only the primary
CC0 ES series is used here. Do not apply this utility to private broker records.
"""

import gzip
import json
from pathlib import Path

import numpy as np

from .m2_sim import read
from .m21_paths import paths

KEY = ["date", "s"]


def proposals(events, scores):
    keys = scores.loc[(scores.base_side != 0) | (scores.full_side != 0), KEY]
    result = keys.merge(events, validate="one_to_one", on=KEY).sort_values(KEY)
    if len(keys) != len(result):
        raise ValueError("A recommendation has no observed visit")
    return result


def record(events, scores, out, *, data=Path("data"), horizon=600):
    """Store differences from contact, including the preceding staleness window."""
    selected = proposals(events, scores)
    with gzip.GzipFile(filename=out, mode="wb", compresslevel=5, mtime=0) as file:
        for day, frame in selected.groupby("date"):
            t, p = read(data / "m2" / (day + ".npy"))[:, :2].T
            t, price = t.astype(int), (p * 4).astype(int)
            for r in frame.itertuples(index=False):
                i = int(t.searchsorted(r.s))
                if int(t[i]) != r.s or int(price[i]) != r.mark:
                    raise ValueError("Decision outside source observation")
                lo = int(t.searchsorted(r.s - 190))
                # Adapt only the evidence saved after a decision. Without a usable
                # recovery by the planned exit, preserve the rest of that session.
                j = int(t.searchsorted(r.s + horizon))
                hi = min(len(t), j + 1)
                if (
                    j >= len(t)
                    or (j >= 1 and t[j] - t[j - 1] > 10)
                    or (np.diff(t[i:hi]) > 10).any()
                    or (np.abs(np.diff(price[i:hi])) > 0.005 * price[i : hi - 1]).any()
                ):
                    hi = len(t)
                if hi < len(t):
                    same = np.where(np.r_[True, np.diff(price[lo:hi]) != 0], t[lo:hi], 0)
                    if (t[lo:hi] - np.maximum.accumulate(same) >= 180).any():
                        hi = len(t)
                row = [day, r.s, (t[lo:hi] - r.s).tolist(), (price[lo:hi] - r.mark).tolist()]
                file.write((json.dumps(row, separators=(",", ":")) + "\n").encode())


def readback(path):
    with gzip.open(path, "rt", encoding="ascii") as f:
        for line in f:
            yield json.loads(line)


def recover(events, scores, path, expected, *, horizon=600):
    """Recover all recommendations' simulated observations and check their paths."""
    import pandas as pd

    selected = proposals(events, scores)
    series = {}
    for event, (day, s, seconds, ticks) in zip(
        selected.itertuples(index=False), readback(path), strict=True
    ):
        if (day, s) != (event.date, event.s) or len(seconds) != len(ticks) or 0 not in seconds:
            raise ValueError("Observation trace key or shape mismatch")
        if any(type(x) is not int for x in [*seconds, *ticks]) or any(
            x >= y for x, y in zip(seconds, seconds[1:])
        ):
            raise ValueError("Invalid relative observation")
        values = series.setdefault(day, {})
        for offset, change in zip(seconds, ticks, strict=True):
            value = (event.mark + change) / 4
            if values.setdefault(s + offset, value) != value:
                raise ValueError("Overlapping paths differ")
    tapes = {day: np.asarray(sorted(points.items()), dtype=float) for day, points in series.items()}
    if len(selected):
        replayed = pd.concat(
            [
                paths(day, tapes[day], frame, horizon=horizon)
                for day, frame in selected.groupby("date")
            ],
            ignore_index=True,
        )
        wanted = expected.merge(selected[KEY], on=KEY, validate="many_to_one")
        order = KEY + ["side", "delay"]

        def ordered(x):
            return x.sort_values(order).reset_index(drop=True)

        pd.testing.assert_frame_equal(
            ordered(replayed), ordered(wanted), check_dtype=False, atol=1e-12, rtol=1e-12
        )
    return tapes
