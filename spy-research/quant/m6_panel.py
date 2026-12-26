"""First-contact observations, blind to later triggers, and a separate plan replay."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from . import m4_context, m4_market, m5_quality, m6_exit, m6_levels
from .m2_sim import MAX_GAP, jump
from .m3_engine import Bar, Engine
from .m3_replay import context, days_from, tape
from .m4_replay import DATA
from .m4_touch import _approach, _offer, _Visit
from .m5_exits import distance, eligible, end
from .m5_panel import cleaned, dump, write_table

STORE = Path("artifacts/m6panels")
OUT = Path("artifacts/model6")
META = "date s level price lo hi mark d atr pts quality".split()
PATH = "side trigger_s entry_s entry exit_s exit stop target stop_trigger_s target_trigger_s reason gross".split()
BOOKS = ("cash", "shadow", "put", "strike")


def scan(day, a, bars, daily, walls, items, seconds=False):
    """Re-arm only on a new qualified excursion. No future paths affect this stream."""
    clock = Engine(seconds=seconds)
    daily = tuple((k.replace("prior_cash_", "prior_day_cash_"), p, w) for k, p, w in daily)
    rows = a.tolist()
    static = [q for q in items if q["matched"]]
    for i, (stamp, p, nq, rty, vix, volume) in enumerate(rows):
        s = clock.now = int(stamp)
        limit = end(day, s)
        if not limit:
            continue
        if (
            clock.bar is None
            or s - clock.seen > MAX_GAP
            or s - clock.moved >= 180
            or limit != end(day, clock.seen)
            or jump(p, clock.es)
        ):
            clock.reset(s)
            start, known, watch, recent = i, {}, {}, []
        m = (s - int(seconds)) // 60
        if m != clock.bar.m:
            clock.complete(bars.get(m - 1))
            clock.bar = Bar(m)
            wall = walls.get((s - 55800) // 300)
            extra = (*daily, ("call_wall", wall[0], 5), ("put_wall", wall[1], 5)) if wall else daily
            zones = clock.map.zones(extra)
            previous, known, watch = known, {}, {}
            for z in zones:
                if z.strength < 4:
                    continue
                key = (z.primary, z.price)
                born = known[key] = previous.get(key, i)
                for tick in range(round(4 * z.lo), round(4 * z.hi) + 1):
                    watch[tick / 4] = (z, born)
        changed = i == start or p != clock.es
        if changed:
            clock.moved = s
        clock.seen, clock.es, clock.nq, clock.rty, clock.vix = s, p, nq, rty, vix
        clock.bar.add(s, p, volume)
        if not changed or s % 60 < 2 or len(clock.bars) < 20 or not eligible(day, s, 30):
            continue
        atr = clock.map.atr
        pts = distance(atr, 10)
        if pts is None:
            continue
        if p in watch:
            z, born = watch[p]
            recent = [r for r in recent if s - r[0] <= 480]
            if not any(abs(z.price - q) <= radius for _, q, radius in recent):
                app = _approach(rows, i, born, z, atr)
                if app:
                    u = _Visit(s, i, z, zones, atr, clock.bars, app)
                    u.observe(s, p)
                    e = _offer(clock, rows, start, i, u, "touch")
                    recent.append((s, z.price, max(1, atr)))
                    yield e, None
        if static and 55800 <= s < 79200:
            for item in static:
                mark = item["price"]
                w = clock.map.band
                if s < item["start"] or abs(p - mark) > w:
                    continue
                d = item["d"]
                if (mark - rows[i - 1][1]) * d <= w:
                    continue
                # The immediately preceding price must be on the intended side.
                # Static menus use every first observed band entry, no approach screen.
                yield (
                    dict(
                        i=i,
                        s=s,
                        level=item["level"],
                        price=mark,
                        lo=mark - w,
                        hi=mark + w,
                        side=d,
                        atr=atr,
                        mark=p,
                    ),
                    item,
                )


def extra_put(w, wall, s):
    """The prior five-minute value at today's current peak strike, even if it rotated."""
    x = dict(fixed_put_ok=0, fixed_put_growth=0.0, fixed_put_log=0.0, fixed_put_seen=0)
    if wall is None or w is None:
        return x
    k = (s - 55800) // 300
    j = w["strikes"].searchsorted(wall[8])
    if j == len(w["strikes"]) or w["strikes"][j] != wall[8]:
        raise ValueError("Strike mismatch")
    g = w["puts"][k, j]
    if not np.isfinite(g) or g <= 0:
        raise ValueError("Invalid put exposure")
    x.update(fixed_put_seen=1, fixed_put_log=float(np.log(g)))
    if k > 0:
        old = w["puts"][k - 1, j]
        if np.isfinite(old) and old > 0:
            x.update(fixed_put_ok=1, fixed_put_growth=float(np.log(g / old)))
    return x


def paths(day, t, p, i, row, control=False):
    args = [row[k] for k in ("lo", "hi", "price", "d", "atr")]
    labels = {}
    for pref, delay in (("", 6), ("slow_", 12)):
        choices = m6_exit.replay(day, t, p, i, *args, delay)
        for plan, v in choices.items():
            if not control or plan == "touch":
                labels.update({pref + plan + "_" + k: v[k] for k in PATH})
    return labels


def observe(day, a, refs, seconds=False, folder=DATA):
    t, p = a[:, 0].astype(int), a[:, 1]
    if (
        not len(t)
        or (np.diff(t) <= 0).any()
        or (t != a[:, 0]).any()
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (p % 0.25).any()
    ):
        raise ValueError("Invalid ES observations")
    counts = Counter(days=1, samples=len(a))
    if m5_quality.roll_window(day):
        counts["roll_days"] = 1
        return counts, [], [], []
    raw = context(folder, "m3bars", day)
    bars = {int(m): tuple(b) for m, *b in raw.tolist()} if raw is not None else {}
    maps = context(folder, "m3walls", day)
    w = m6_levels.load_walls(day, folder)
    walls = (
        {k: tuple(v) for k, v in enumerate(maps.tolist()) if np.isfinite(v).all()}
        if maps is not None
        else {}
    )
    if walls and w is None:
        raise ValueError("Build the M6 options cache first")
    items = m6_levels.menu(day, a, refs, folder) if not seconds else []
    for key in ("cash", "put"):
        counts[key + "_days"] = int(any(q["matched"] and q["book"] == key for q in items))
    daily, prior = refs
    events = list(scan(day, a, bars, daily, walls, items, seconds))
    status = m5_quality.assess(day, a, [e["i"] for e, item in events], seconds=seconds, data=folder)
    series, news = m4_market.macro(folder)
    flow = context(folder, "m4flow", day)
    main, controls, seen = [], [], set()
    for (e, item), ok, quality in zip(events, status.ok, status.quality, strict=True):
        s, i, d = e["s"], e["i"], e["side"]
        if item is None:
            counts["contacts"] += 1
        if not ok:
            if item is None:
                counts[quality] += 1
            continue
        row = dict(
            date=day,
            d=d,
            pts=distance(e["atr"], 10),
            quality=quality,
            **{k: e[k] for k in ("s", "level", "price", "lo", "hi", "mark", "atr")},
        )
        if item is not None:
            book = item["book"]
            key = (book, item["level"])
            if key in seen or (book, s) in seen:
                continue
            seen.update([key, (book, s)])
            row.update({k: item[k] for k in ("book", "anchor", "distance", "strike")})
            row.update(m6_levels.features(item, s))
            counts[book] += 1
            controls.append(row)
            continue
        k = (s - 55800) // 300
        x = e["x"]
        x.update(
            m4_context.features(
                a, i, d, e["price"], e["atr"], walls.get(k), walls.get(k - 1), e["start"]
            )
        )
        x.update(m4_market.features(a, e, prior, raw, day, series, news))
        x.update(m4_market.flow_features(flow, s, a[i, 2], d))
        x.update(extra_put(w, walls.get(k), s))
        if not np.isfinite(list(x.values())).all():
            raise ValueError("Nonfinite feature")
        row.update(cleaned(e, t, p))
        counts["usable"] += 1
        counts[quality] += 1
        main.append(row)
    menus = [dict(date=day, **{k: v for k, v in item.items() if k != "_walls"}) for item in items]
    return counts, main, controls, menus


def daily(job):
    day, refs, seconds = job
    a, _ = tape(DATA, day, seconds)
    t, p = a[:, 0].astype(int), a[:, 1]
    counts, main, controls, menus = observe(day, a, refs, seconds)
    for values, control in ((main, False), (controls, True)):
        for row in values:
            i = int(t.searchsorted(row["s"]))
            row.update(paths(day, t, p, i, row, control))
    return counts, main, controls, menus


def read(kind, years):
    import duckdb

    keys = (
        ["date", "book", "level"]
        if kind == "menu"
        else ["date", "s"] + (["book"] if kind == "controls" else [])
    )
    with duckdb.connect(config={"threads": 1}) as db:
        parts = [str(STORE / f"{y}-{kind}.parquet") for y in years]
        a = db.read_parquet(parts, union_by_name=True).order(",".join(keys)).df()
    if a.duplicated(keys).any():
        raise ValueError("Duplicate event")
    return a


def build(years, workers=3):
    STORE.mkdir(exist_ok=True, parents=True)
    dates = days_from(DATA)
    requested = [d for d in dates if d[:4] in {str(y) for y in years}]
    if "seconds" in years:
        requested.extend(days_from(DATA, True))
    refs = m4_market.prior_days(DATA, max(requested))
    start = monotonic()
    with ProcessPoolExecutor(workers) as pool:
        for year in years:
            second = year == "seconds"
            days = (
                days_from(DATA, True) if second else [d for d in dates if d.startswith(str(year))]
            )
            blocks = {"events": [], "controls": [], "menu": []}
            counts = Counter()
            for c, main, controls, menus in pool.map(
                daily, [(d, refs[d], second) for d in days], chunksize=1
            ):
                counts.update(c)
                for table, rows in zip(blocks.values(), (main, controls, menus), strict=True):
                    table.extend(rows)
            for kind, rows in blocks.items():
                if not rows:
                    continue
                a = pd.DataFrame.from_records(rows)
                for name in a:
                    if a[name].isna().all():
                        a[name] = a[name].astype(float)
                write_table(STORE / f"{year}-{kind}.parquet", a)
            dump(STORE / f"{year}.json", dict(counts))
            print(year, counts, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--years", nargs="+", default=[*range(2020, 2027), "seconds"])
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    build(args.years, args.workers)
