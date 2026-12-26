"""Private Model 5 tables. Features are assembled before any counterfactual fills."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from . import m5_events, m5_exits, m5_market, m5_quality
from .m3_replay import days_from, tape
from .m4_replay import DATA, encode

STORE = Path("artifacts/m5panels")
OUT = Path("artifacts/model5")
FIELDS = ["s", "side", "family", "level", "price", "lo", "hi", "mark"]
META = ["date", *FIELDS, "minutes", "pts"]
KEYS = ["date", "s", "minutes"]
SUFFIX = {1: "long", -1: "short"}
FILLED = ("time", "stop", "gap")


def dump(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, default=encode, allow_nan=False, separators=(",", ":"))
    p.write_text(text + "\n", encoding="utf-8")


def opening_ok(t, p, s):
    if s < 57600:
        return False
    i, j = t.searchsorted([55800, 57600])
    if j >= len(t) or t[j] > s or t[j] > 57610 or t[i] > 55810:
        return False
    u, v = t[i : j + 1], p[i : j + 1]
    changes = np.diff(v)
    moved = np.maximum.accumulate(np.where(np.r_[True, changes != 0], u, 0))
    return not (
        np.any(np.diff(u) > 10)
        or np.any(abs(changes) > 0.005 * v[:-1])
        or np.any(u[1:] - moved[:-1] >= 180)
        or np.ptp(v) <= 0
    )


def cleaned(e, t, p):
    x = dict(e["x"])
    for name in ("market_overnight", "market_session_net"):
        x.pop(name)
    if x["market_opening_seen"] and not opening_ok(t, p, e["s"]):
        for k in ("move", "rel", "seen"):
            x["market_opening_" + k] = 0
    return {"x_" + k: float(v) for k, v in x.items()}


def daily(job):
    day, seconds = job
    a, _ = tape(DATA, day, seconds)
    t, p = a[:, 0].astype(int), a[:, 1]
    source = m5_events.read_day(day, seconds)
    events = source["events"]
    idx = np.asarray([e["i"] for e in events], dtype=int)
    quality = m5_quality.assess(day, a, idx, seconds=seconds)
    g = m5_market.features(day, a, idx)
    counts = Counter(days=1, samples=len(a), events=len(events))
    records = []
    for j, e in enumerate(events):
        i, s = e["i"], e["s"]
        if s != t[i] or e["mark"] != p[i]:
            raise ValueError("Snapshot cache mismatch")
        status = quality.quality.iat[j]
        if not quality.ok.iat[j] or s % 60 < 2:
            counts[status if not quality.ok.iat[j] else "publication"] += 1
            continue
        row = dict(
            date=day,
            quality=status,
            **{k: e[k] for k in FIELDS},
            **cleaned(e, t, p),
            **g.iloc[j].to_dict(),
        )
        used = False
        for minutes in m5_exits.MINUTES:
            pts = m5_exits.distance(e["atr"], minutes)
            if pts is None or not m5_exits.eligible(day, s, minutes):
                continue
            used = True
            labels = {}
            for pre, delay in (("", 6), ("slow_", 12)):
                pair = m5_exits.replay(day, t, p, i, minutes, pts, delay)
                for sign, col in SUFFIX.items():
                    labels.update({pre + col + "_" + k: v for k, v in pair[sign].items()})
            records.append(dict(**row, minutes=minutes, pts=pts, **labels))
        if used:
            counts["usable"] += 1
            counts[status] += 1
            counts[e["family"]] += 1
        else:
            counts["ineligible"] += 1
    grid = None
    if not seconds and not m5_quality.roll_window(day):
        grid = m5_market.grid(day, a)
        if len(grid):
            ids = t.searchsorted(grid.s.to_numpy())
            if (t[ids] != grid.s.to_numpy()).any():
                raise ValueError("Grid alignment")
            good = m5_quality.assess(day, a, ids).ok.to_numpy()
            grid = grid.loc[good]
            counts["grid"] = len(grid)
    counts["pairs"] = len(records)
    return counts, records, grid


def write_table(path, frame):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        db.register("records", frame)
        db.execute("COPY records TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(path)])


def read_table(name, through):
    import duckdb

    paths = [str(STORE / (str(y) + "-" + name + ".parquet")) for y in range(2020, through + 1)]
    if name == "seconds":
        paths = [str(STORE / "seconds.parquet")]
    with duckdb.connect(config={"threads": 1}) as db:
        result = db.read_parquet(paths).order("date,s,minutes").df()
    if result.duplicated(KEYS).any():
        raise ValueError("Duplicate decision")
    return result


def build(years, workers):
    STORE.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    with ProcessPoolExecutor(workers) as pool:
        for year in years:
            seconds = year == "seconds"
            days = [d for d in days_from(DATA, seconds) if seconds or d.startswith(str(year))]
            jobs = [(d, seconds) for d in days]
            counts = Counter()
            rows, grids = [], []
            for c, r, g in pool.map(daily, jobs, chunksize=3):
                counts.update(c)
                rows.extend(r)
                if g is not None and len(g):
                    grids.append(g)
            frame = pd.DataFrame.from_records(rows)
            for k in frame:
                if (
                    k not in ("date", "quality", "family", "level")
                    and not k.endswith("_reason")
                    and frame[k].isna().any()
                ):
                    frame[k] = frame[k].astype(float)
            if not seconds:
                write_table(STORE / f"{year}-grid.parquet", pd.concat(grids, ignore_index=True))
            write_table(STORE / ("seconds.parquet" if seconds else f"{year}-events.parquet"), frame)
            dump(STORE / f"{year}.json", counts)
            print(year, counts, round(monotonic() - start, 1), flush=True)
            del rows, grids, frame


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", default=[*range(2020, 2027), "seconds"])
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    build(args.years, args.workers)
