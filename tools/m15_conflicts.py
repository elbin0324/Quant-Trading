"""Falsification diagnostic for missed V15 barriers on strictly interior ES minutes."""

import argparse
import json
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m5_exits import TICK
from quant.m5_panel import dump
from quant.m13_signal import KEY
from quant.m15_feed import ANNUAL, opens
from tools.m13_challenge import DRAWS, SEED, Months

OUT = Path("artifacts/model15")
PRIOR = Path("artifacts/model14")
FIELDS = [
    *KEY,
    "visit_s",
    "visit",
    "level",
    "excursion",
    "quality",
    "trigger",
    "rule",
    "n_entry_s",
    "n_split_reason",
]
CODES = {".": "none", "U": "upper", "L": "lower", "B": "both"}


def bounds(row):
    """Window before the first sampled hit or a ten-minute timeout."""
    deadline = row.visit_s + 600
    hit = pd.notna(row.trigger) and row.trigger <= deadline
    end_s = int(row.trigger) if hit else deadline
    first = row.visit_s // 60 + 1
    count = max(0, (end_s - 1) // 60 - first)
    width = ceil(2 * row.excursion) * TICK
    if (
        not width > 0
        or row.visit_s < 0
        or row.visit_s > end_s
        or row.level % TICK
        or (abs(row.visit - row.level) >= width) != (end_s == row.visit_s)
        or (hit and row.rule not in (-1, 1))
    ):
        raise ValueError("Invalid first passage")
    if row.date > ANNUAL[1]:
        status = "outside_window"
    elif row.quality != "aligned":
        status = "unaligned"
    elif row.visit_s == end_s:
        status = "at_contact"
    elif row.n_split_reason != "time" or pd.isna(row.n_entry_s):
        status = "interrupted"
    elif hit and end_s <= row.n_entry_s:
        status = "by_entry"
    elif count == 0:
        status = "no_full_minute"
    else:
        status = "eligible"
    return status, first, end_s, count, width


def trace(high, low, level, width):
    return "".join(
        "B" if up and down else "U" if up else "L" if down else "."
        for up, down in zip(high >= level + width, low <= level - width, strict=True)
    )


def first_hit(code, minute):
    for i, symbol in enumerate(code):
        if symbol != ".":
            return CODES[symbol], minute + i
    return "none", None


def evidence(row, bars):
    status, first, stop, count, width = bounds(row)
    out = {key: getattr(row, key) for key in KEY}
    out.update(status=status, first_minute=first, end_s=stop, minutes=count)
    if status != "eligible":
        return out
    if bars is None or bars.shape[1] < first + count:
        return dict(out, status="missing_minute")
    if not np.isfinite(bars[:, first : first + count]).all():
        return dict(out, status="missing_minute")
    high, low = bars[:, first : first + count]
    code = trace(high, low, row.level, width)
    deep = trace(high, low, row.level, width + TICK)
    hit, minute = first_hit(code, first)
    return dict(out, status="matched", trace=code, deep_trace=deep, hit=hit, hit_minute=minute)


def collect(panel, data):
    rows = []
    for day, group in panel.groupby("date"):
        path = data / "m3bars" / (day + ".npy")
        bars = None
        if day <= ANNUAL[1] and path.exists():
            raw = np.load(path, allow_pickle=False)
            # Apply identical tick and minute checks to all OHLC fields.
            o, high, low, close = [opens(raw[:, [0, k]]) for k in range(1, 5)]
            if (high < np.maximum(o, close)).any() or (low > np.minimum(o, close)).any():
                raise ValueError("Invalid minute range")
            bars = np.stack((high, low))
        rows.extend(evidence(row, bars) for row in group.itertuples(index=False))
    return pd.DataFrame(rows)


def classify(row):
    status, first, stop, count, _ = bounds(row)
    if (row.first_minute, row.end_s, row.minutes) != (first, stop, count):
        raise ValueError("Incorrect minute window")
    if row.status != "matched":
        if (
            row.status != ("missing_minute" if status == "eligible" else status)
            or pd.notna([row.trace, row.deep_trace, row.hit, row.hit_minute]).any()
        ):
            raise ValueError("Invalid exclusion")
        return None, None, None
    if (
        status != "eligible"
        or not isinstance(row.trace, str)
        or not isinstance(row.deep_trace, str)
        or len(row.trace) != count
        or len(row.deep_trace) != count
        or any(
            c not in CODES or d not in CODES or (c != "B" and d not in (".", c))
            for c, d in zip(row.trace, row.deep_trace, strict=True)
        )
    ):
        raise ValueError("Inconsistent barrier flags")
    hit, minute = first_hit(row.trace, first)
    if hit != row.hit or not (
        minute == row.hit_minute or minute is None and pd.isna(row.hit_minute)
    ):
        raise ValueError("Invalid earlier hit")
    # Retest on whole bars that began strictly after the simulated entry.
    begin = max(first, int(row.n_entry_s) // 60 + 1)
    post = row.trace[begin - first :]
    post_hit = first_hit(post, begin)[0] if post else None
    if hit == "none":
        outcome = "none"
    elif pd.isna(row.trigger) or row.trigger > stop:
        outcome = "timeout"
    elif hit == "both":
        outcome = "ambiguous"
    elif (hit == "upper") == (row.rule == 1):
        outcome = "same"
    else:
        outcome = "opposite"
    return outcome, post_hit, "." * count != row.deep_trace


def summarize(frame, days):
    a = frame.loc[frame.status.eq("matched")].reset_index(drop=True)
    out = dict(n=len(a), coverage=frame.status.value_counts().to_dict())
    if not len(a):
        return out
    months = Months([day for day in days if day <= ANNUAL[1]], a.date)
    any_hit = a.hit.ne("none")
    post = a.post_hit.notna()
    out.update(
        days=a.date.nunique(),
        minutes=int(a.minutes.sum()),
        earlier=int(any_hit.sum()),
        earlier_days=a.date[any_hit].nunique(),
        deep=int(a.deep.sum()),
        by_first_hit=a.hit.value_counts().to_dict(),
        vs_sample=a.outcome.value_counts().to_dict(),
        post_entry_n=int(post.sum()),
        post_entry_hits=int((post & a.post_hit.ne("none")).sum()),
        first_hit_bar_spans_entry=int((a.hit_minute * 60 <= a.n_entry_s).sum()),
        median_lead_seconds_at_bar_end=float(
            (a.end_s[any_hit] - 60 * (1 + a.hit_minute[any_hit])).median()
        )
        if any_hit.any()
        else None,
        shares=months.means(
            np.ones(len(a), bool), earlier=any_hit.astype(float), deep=a.deep.astype(float)
        ),
    )
    return out


def study(panel, flags, days):
    frame = panel.merge(flags, on=KEY, validate="1:1", how="outer", indicator=True)
    if not frame._merge.eq("both").all() or not frame.date.isin(days).all():
        raise ValueError("Unmatched first visits")
    labels = [classify(row) for row in frame.itertuples(index=False)]
    frame[["outcome", "post_hit", "deep"]] = pd.DataFrame(labels, index=frame.index)
    return dict(
        draws=DRAWS,
        seed=SEED,
        all=summarize(frame, days),
        recent=summarize(frame[frame.date >= "2025"], [d for d in days if d >= "2025"]),
    )


def write(root=OUT, *, source=PRIOR, data=Path("data"), rebuild=False):
    days = json.loads((source / "summary.json").read_text())["days"]
    visits = pd.read_csv(root / "timing.csv.gz", usecols=FIELDS, float_precision="round_trip")
    panel = visits.loc[visits.date.ge(ANNUAL[0]) & visits.stage.eq(1)]
    path = root / "conflicts.csv.gz"
    flags = collect(panel, data) if rebuild else pd.read_csv(path)
    result = study(panel, flags, days)
    if rebuild:
        flags.to_csv(
            path, index=False, float_format="%.0f", compression={"method": "gzip", "mtime": 0}
        )
    dump(root / "conflicts.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=OUT)
    parser.add_argument("--source", type=Path, default=PRIOR)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--rebuild", action="store_true")
    print(write(**vars(parser.parse_args())))
