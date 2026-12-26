"""Rebuild confirmed contacts from raw observations with the historical ES clock.

The frozen Model 4 functions implement a single visit and its observable features.
Only session transitions and eligibility for further research change here.
"""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from math import isfinite
from pathlib import Path
from time import monotonic

import numpy as np

from . import m4_context, m4_market
from .m2_sim import MAX_GAP, jump
from .m3_engine import Bar, Engine
from .m3_levels import TICK
from .m3_replay import context, days_from, tape
from .m4_replay import DATA, encode
from .m4_touch import _approach, _offer, _Visit
from .m5_exits import end

CACHE = Path("artifacts/m5events")


def events(day, a, bars, daily, walls, seconds=False):
    """Yield one decision at most per fresh observation, priced at the ES signal mark.

    a contains session second, ES, NQ, RTY, VIX and ES volume increment.
    Pass previously known daily levels, completed OHLCV by minute and published
    walls by five-minute cash slot. Bar-end observations are assigned to s-1
    with seconds=True, but always become actionable at s.
    """
    clock = Engine(seconds=seconds)
    # Let prior cash and full-session highs/lows share the extreme-price vote.
    daily = tuple((k.replace("prior_cash_", "prior_day_cash_"), p, w) for k, p, w in daily)
    tape = a.tolist()
    for i, (stamp, p, nq, rty, vix, volume) in enumerate(tape):
        if not clock.now < stamp < 82800 or stamp != int(stamp):
            raise ValueError("Clock must advance within one session")
        s = clock.now = int(stamp)
        limit = end(day, s)
        if not limit:
            continue
        if not (isfinite(p) and p > 0 and p % TICK == 0):
            raise ValueError("Invalid ES observation")
        if (
            clock.bar is None
            or s - clock.seen > MAX_GAP
            or s - clock.moved >= 180
            or limit != end(day, clock.seen)
            or jump(p, clock.es)
        ):
            clock.reset(s)
            start, known, watch, live, recent = i, {}, {}, [], []
        m = (s - int(seconds)) // 60
        if m != clock.bar.m:
            clock.complete(bars.get(m - 1))
            clock.bar = Bar(m)
            extra = daily
            wall = walls.get((s - 55800) // 300)
            if wall:
                extra = (*daily, ("call_wall", wall[0], 5), ("put_wall", wall[1], 5))
            zones = clock.map.zones(extra)
            previous, known, watch = known, {}, {}
            for z in zones:
                if z.strength < 4:
                    continue
                key = (z.primary, z.price)
                born = known[key] = previous.get(key, i)
                for tick in range(round(4 * z.lo), round(4 * z.hi) + 1):
                    watch[tick * TICK] = (z, born)
        changed = i == start or p != clock.es
        if changed:
            clock.moved = s
        clock.seen, clock.es, clock.nq, clock.rty, clock.vix = s, p, nq, rty, vix
        clock.bar.add(s, p, volume)
        if changed and p in watch:
            z, born = watch[p]
            atr = clock.map.atr
            recent = [(t, q, r) for t, q, r in recent if s - t <= 480]
            if not any(abs(z.price - q) <= r for t, q, r in recent) and not any(
                abs(z.price - u.z.price) <= max(1, u.atr) for u in live
            ):
                approach = _approach(tape, i, born, z, atr)
                if approach:
                    live.append(_Visit(s, i, z, zones, atr, clock.bars, approach))
        if not live:
            continue
        best = None
        for u in live:
            family = u.observe(s, p)
            if family and (best is None or u.z.strength > best[0].z.strength):
                best = u, family
        live = [u for u in live if not u.dead]
        if best and s - clock.moved < 30 and limit - s >= 90:
            u, family = best
            recent.append((s, u.z.price, max(1, u.atr)))
            yield _offer(clock, tape, start, i, *best)


def stream(day, a, refs, seconds=False, folder=DATA):
    raw = context(folder, "m3bars", day)
    bars = {int(m): tuple(row) for m, *row in raw.tolist()} if raw is not None else {}
    options = context(folder, "m3walls", day)
    walls = (
        {k: tuple(w) for k, w in enumerate(options.tolist()) if np.isfinite(w).all()}
        if options is not None
        else {}
    )
    nq = context(folder, "m4flow", day)
    series, news = m4_market.macro(folder)
    daily, prior = refs
    prev = -1
    for e in events(day, a, bars, daily, walls, seconds):
        s, i, d = e["s"], e["i"], e["side"]
        if not prev < s == a[i, 0] or e["family"] not in ("reject", "break", "retest"):
            raise ValueError("Invalid event order or family")
        prev = s
        k = (s - 55800) // 300
        x = e["x"]
        x.update(
            m4_context.features(
                a, i, d, e["price"], e["atr"], walls.get(k), walls.get(k - 1), e["start"]
            )
        )
        x.update(m4_market.features(a, e, prior, raw, day, series, news))
        x.update(m4_market.flow_features(nq, s, a[i, 2], d))
        if not np.isfinite(list(x.values())).all():
            raise ValueError("Invalid context")
        yield e


def generate(job):
    day, seconds, refs = job
    a, _ = tape(DATA, day, seconds)
    content = list(stream(day, a, refs, seconds))
    filename = CACHE / ("seconds" if seconds else "main") / (day + ".json.gz")
    text = json.dumps(
        dict(date=day, samples=len(a), events=content),
        allow_nan=False,
        default=encode,
        separators=(",", ":"),
    )
    temp = filename.with_suffix(".part")
    temp.write_bytes(gzip.compress(text.encode(), compresslevel=1, mtime=0))
    temp.replace(filename)
    return day, len(content)


def read_day(day, seconds=False):
    path = CACHE / ("seconds" if seconds else "main") / (day + ".json.gz")
    d = json.loads(gzip.decompress(path.read_bytes()))
    if d["date"] != day:
        raise ValueError("Mismatched date")
    return d


def build(workers):
    start = monotonic()
    dates = days_from(DATA)
    refs = m4_market.prior_days(DATA, max(dates))
    jobs = []
    for seconds in (False, True):
        (CACHE / ("seconds" if seconds else "main")).mkdir(parents=True, exist_ok=True)
        jobs.extend((d, seconds, refs[d]) for d in days_from(DATA, seconds))
    n = 0
    with ProcessPoolExecutor(workers) as pool:
        for i, (day, count) in enumerate(pool.map(generate, jobs, chunksize=4), 1):
            n += count
            if i % 100 == 0 or i == len(jobs) or i == len(dates):
                print(i, day, n, round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    build(cli.parse_args().workers)
