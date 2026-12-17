"""Run the streaming detector and label its alternatives on separate observation paths."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np

from .m2_sim import read, sessions
from .m3_daily import past
from .m3_engine import Engine
from .m3_exits import path


def context(data, name, day):
    f = data / name / (day + ".npy")
    return np.load(f, allow_pickle=False) if f.exists() else None


def tape(data, day, seconds):
    if not seconds:
        a = read(data / "m2" / f"{day}.npy")
        aux = context(data, "m3aux", day)
        if len(aux) != len(a):
            raise ValueError("Mismatched activity")
        return np.column_stack((a, aux[:, 0])), None
    a = context(data, "m3_second", day)
    a = a[a[:, 0] < 82800]
    peer = context(data, "m2", day)
    side = np.full((len(a), 3), np.nan)
    if peer is not None:
        idx = peer[:, 0].searchsorted(a[:, 0], side="right") - 1
        valid = (idx >= 0) & (a[:, 0] - peer[idx, 0] <= 6)
        side[valid] = peer[idx[valid], 2:5]
    return np.column_stack((a[:, :2], side, a[:, 2])), a[:, 3]


def generate(job):
    data, out, day, seconds = job
    a, micro = tape(data, day, seconds)
    t = a[:, 0].astype(int).tolist()
    p = a[:, 1].tolist()
    if seconds:
        mask = np.isfinite(micro)
        mt, mp = a[mask, 0].astype(int).tolist(), micro[mask].tolist()
        mes_index = {s: i for i, s in enumerate(mt)}
    raw = context(data, "m3bars", day)
    bars = {int(m): tuple(v) for m, *v in raw.tolist()} if raw is not None else {}
    raw = context(data, "m3walls", day)
    walls = (
        {i: tuple(v) for i, v in enumerate(raw.tolist()) if all(np.isfinite(v))}
        if raw is not None
        else {}
    )
    engine = Engine(past(data, day), seconds)
    events = []
    last_min = -1
    for i, quote in enumerate(a[:, 1:].tolist()):
        s = t[i]
        m = (s - int(seconds)) // 60
        if m != last_min:
            external = bars.get(m - 1)
            last_min = m
        else:
            external = None
        k = (s - 55800) // 300
        wall, old = walls.get(k), walls.get(k - 1)
        event = engine.tick(s, quote, completed=external, wall=wall, prev_wall=old)
        if event:
            for plan in event["plans"]:
                row = dict(s=s, mark=p[i], side=event["side"], **plan)
                plan["normal"] = path(row, t, p, i)
                plan["slow"] = path(row, t, p, i, delay=12)
                if seconds and s in mes_index:
                    j = mes_index[s]
                    plan["mes"] = path(dict(row, mark=mp[j]), mt, mp, j)
            events.append(event)
    stats = dict(
        engine.count,
        samples=len(t),
        days=1,
        wall_days=int(bool(walls)),
        paired=len(mt) if seconds else 0,
    )
    dst = out / (day + ".json.gz")
    content = json.dumps(
        dict(date=day, stats=stats, events=events), separators=(",", ":"), allow_nan=False
    )
    dst.write_bytes(gzip.compress(content.encode(), compresslevel=2, mtime=0))
    return stats


def days_from(data, seconds=False):
    directory = data / ("m3_second" if seconds else "m2")
    return [day for day in sessions() if (directory / (day + ".npy")).exists()]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=Path("data"))
    cli.add_argument("--out", type=Path, default=Path("artifacts/m3events"))
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--seconds", action="store_true")
    cli.add_argument("--year")
    cli.add_argument("--sample", type=int, default=1)
    args = cli.parse_args()
    out = args.out / ("seconds" if args.seconds else "main")
    out.mkdir(parents=True, exist_ok=True)
    days = [d for d in days_from(args.data, args.seconds) if d.startswith(args.year or "")][
        :: args.sample
    ]
    jobs = [(args.data, out, d, args.seconds) for d in days]
    start = monotonic()
    c = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n, stats in enumerate(pool.map(generate, jobs, chunksize=2), 1):
            c.update(stats)
            if n % 100 == 0 or n == len(jobs):
                print(n, days[n - 1], round(monotonic() - start, 1), c["actions"], flush=True)
    print(c)


if __name__ == "__main__":
    main()
