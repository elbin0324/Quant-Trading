"""Reprice the two directions of a confirmed setup. See docs/m2-pair.md."""

from bisect import bisect_left
from datetime import date
from itertools import groupby
from math import ceil, isfinite
from operator import itemgetter
from pathlib import Path

from .m2_price import TICK
from .m2_sim import USD, path, read

HORIZON = 45 * 60
MAX_POINTS = 60.0 / USD


def transform(row: dict, fade: bool) -> dict:
    """Build a fresh decision at the original signal time using only known fields.

    Keep the feature vector oriented to the original setup on both paths.
    A later forecast can then compare the two payoffs at the same input.
    """
    side, mark, stop = row["side"], row["mark"], row["stop"]
    width = side * (mark - stop)
    if (
        side not in (-1, 1)
        or not isinstance(fade, bool)
        or not all(isfinite(p) and p > 0 and p % TICK == 0 for p in (mark, stop))
        or not 0 < width <= MAX_POINTS
        or row["risk"] != width * USD
    ):
        raise ValueError("Invalid setup direction, price grid or original risk")
    distance = min(MAX_POINTS, TICK * ceil(1.5 * width / TICK))
    direction = -side if fade else side
    new = {k: row[k] for k in ("s", "kind", "source", "level", "mark")}
    if "date" in row:
        new["date"] = row["date"]
    return dict(
        new,
        original_side=side,
        fade=fade,
        side=direction,
        stop=mark - direction * distance,
        target=None,
        horizon=HORIZON,
        risk=distance * USD,
        features=row["features"].copy(),
    )


def augment(rows: list[dict], folder: Path) -> list[dict]:
    """Attach independent ordinary and delayed payoffs for each direction.

    Only the signal timestamp and mark must match the tape. A missing
    subsequent mark is handled by the same simulator as the original study.
    """
    out = []
    for day, group in groupby(rows, key=itemgetter("date")):
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Expected ISO trade date")
        tape = read(Path(folder) / (day + ".npy"))
        times = tape[:, 0].astype(int).tolist()
        prices = tape[:, 1].tolist()
        for row in group:
            i = bisect_left(times, row["s"])
            if i == len(times) or times[i] != row["s"] or prices[i] != row["mark"]:
                raise ValueError(f"Signal does not match the ES tape for {day}")
            result = row.copy()
            for key in ("follow", "fade"):
                action = transform(row, fade=key == "fade")
                ordinary = path(action, times, prices, i)
                delayed = path(action, times, prices, i, 12)
                result[key] = dict(action, **ordinary, delayed=delayed)
            out.append(result)
    return out
