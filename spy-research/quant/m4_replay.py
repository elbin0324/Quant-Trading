"""Cache independent ES reaction episodes, before choosing an entry or seeing its payoff."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from . import m4_context, m4_exits, m4_market, m4_touch
from .m3_replay import context, days_from, tape

DATA = Path("data")
CACHE = Path("artifacts/m4events")
DEST = Path("artifacts/model4")
SPLIT = "2025-01-01"


def encode(value):
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value))


def inputs(day, seconds, refs, data=DATA):
    a, micro = tape(data, day, seconds)
    raw = context(data, "m3bars", day)
    bars = {int(m): tuple(row) for m, *row in raw.tolist()} if raw is not None else {}
    options = context(data, "m3walls", day)
    walls = (
        {k: tuple(w) for k, w in enumerate(options.tolist()) if np.isfinite(w).all()}
        if options is not None
        else {}
    )
    nq = context(data, "m4flow", day)
    series, news = m4_market.macro(data)
    daily, prior = refs

    def stream():
        prev = -1
        for e in m4_touch.events(a, bars, daily, walls, seconds=seconds):
            s, i, d = e["s"], e["i"], e["side"]
            if not prev < s == a[i, 0] or e["family"] not in ("reject", "break", "retest"):
                raise ValueError("Out of order or unconfirmed signal")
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
            x.update(atr=e["atr"], side=d)
            if not np.isfinite(list(x.values())).all():
                raise ValueError("Invalid predictors")
            yield e

    return a, micro, stream()


def paired(event, mt, mp, plans):
    """Use ES signal geometry. Start the MES simulation at the same timestamp or skip."""
    s = event["s"]
    i = mt.searchsorted(s)
    if i == len(mt) or mt[i] != s or abs(mp[i] - event["mark"]) > 2:
        return {}
    out = {}
    for name, plan in plans.items():
        if plan is None:
            continue
        order = m4_exits.Attempt(dict(event | plan, mark=mp[i]))
        for j in range(i + 1, len(mt)):
            result = order.advance(int(mt[j]), float(mp[j]))
            if result is not None:
                out[name] = result
                break
        else:
            out[name] = order.finish()
    return out


def generate(job):
    day, folder, seconds, refs = job
    a, micro, stream = inputs(day, seconds, refs)
    t, p = a[:, 0].astype(int).copy(), a[:, 1].copy()
    if seconds:
        good = np.isfinite(micro)
        mt, mp = t[good], micro[good]
    stats = Counter(days=1, samples=len(a), paired=len(mt) if seconds else 0)
    content = []
    for e in stream:
        stats["confirmed"] += 1
        normal = m4_exits.label(e, t, p)
        active = {n: plan for n, plan in normal.items() if plan is not None}
        if not active:
            continue
        slow = m4_exits.label(e, t, p, delay=12)
        comparison = paired(e, mt, mp, m4_exits.plans(e)) if seconds else {}
        for key, plan in active.items():
            plan["slow"] = slow[key]
            plan["mes"] = comparison.get(key)
            stats[plan["reason"]] += 1
        e["actions"] = active
        stats.update(
            opportunities=1,
            actions=len(active),
            flow=e["x"]["flow_known"],
            estimated=e["x"]["flow_estimated"],
            news=e["x"]["market_news_any"],
            walls=e["x"].get("ctx_opt_present", 0),
        )
        stats[e["family"]] += 1
        content.append(e)
    text = json.dumps(
        dict(date=day, stats=stats, events=content),
        allow_nan=False,
        default=encode,
        separators=(",", ":"),
    )
    path = folder / (day + ".json.gz")
    temp = path.with_suffix(".part")
    temp.write_bytes(gzip.compress(text.encode(), compresslevel=2, mtime=0))
    temp.replace(path)
    return stats


def read_day(day, mode="main", cache=CACHE):
    data = json.loads(gzip.decompress((cache / mode / (day + ".json.gz")).read_bytes()))
    if data["date"] != day:
        raise ValueError("Event date mismatch")
    return data


def panel(days, mode="main", cache=CACHE):
    fields = ("s", "family", "level", "price", "mark", "side", "lo", "hi")
    action = (
        "plan",
        "stop",
        "target",
        "risk",
        "risk_pts",
        "reward_pts",
        "horizon",
        "reason",
        "entry_s",
        "exit_s",
        "entry",
        "exit",
        "gross",
        "cost",
        "net",
        "mfe_pts",
        "mae_pts",
        "hold_s",
    )
    outcomes = ("gross", "net", "reason", "exit_s", "entry_s", "entry", "exit")
    frames = []
    names = None
    counts = Counter()
    for day in days:
        obj = read_day(day, mode, cache)
        counts.update(obj["stats"])
        rows = []
        for event in obj["events"]:
            x = event["x"]
            if names is None:
                names = tuple(sorted(x))
            if x.keys() != set(names):
                raise ValueError("Schema drift")
            base = [day] + [event[k] for k in fields]
            features = [x[k] for k in names]
            for name, plan in sorted(event["actions"].items()):
                rows.append(
                    base
                    + [plan.get(k) for k in action]
                    + [(plan[src] or {}).get(k) for src in ("slow", "mes") for k in outcomes]
                    + features
                )
        if rows:
            frames.append(np.asarray(rows, dtype=object))
        if len(frames) >= 96:
            yield_block = np.concatenate(frames)
            frames = [yield_block]
    if not frames:
        raise ValueError("Empty replay")
    cols = (
        ["date", *fields, *action]
        + [src + "_" + k for src in ("slow", "mes") for k in outcomes]
        + ["x_" + k for k in names]
    )
    arr = np.concatenate(frames)
    strings = {"date", "family", "plan", "level", "reason", "slow_reason", "mes_reason"}
    return pd.DataFrame(
        {k: arr[:, j] if k in strings else arr[:, j].astype(float) for j, k in enumerate(cols)}
    ), counts


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--stage", choices=["dev", "test", "seconds"], default="dev")
    args.add_argument("--sample", type=int, default=1)
    args.add_argument("--workers", type=int, default=3)
    args.add_argument("--cache", type=Path, default=CACHE)
    cfg = args.parse_args()
    seconds = cfg.stage == "seconds"
    days = [d for d in days_from(DATA, seconds) if (d < SPLIT) == (cfg.stage == "dev")][
        :: cfg.sample
    ]
    start = monotonic()
    history = m4_market.prior_days(DATA, max(days))
    out = cfg.cache / ("seconds" if seconds else "main")
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(d, out, seconds, history[d]) for d in days]
    counter = Counter()
    with ProcessPoolExecutor(cfg.workers) as pool:
        for i, stats in enumerate(pool.map(generate, jobs, chunksize=2), 1):
            counter.update(stats)
            if i % 100 == 0 or i == len(days):
                print(
                    i,
                    days[i - 1],
                    round(monotonic() - start, 2),
                    counter["opportunities"],
                    counter["actions"],
                    flush=True,
                )
    print(counter)


if __name__ == "__main__":
    main()
