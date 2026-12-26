"""Check stored Model 6 paths by independently advancing each plan one mark at a time."""

import argparse
import json
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import ceil, isfinite
from pathlib import Path

STORE = Path("artifacts/m6panels")
PLANS = ("touch", "delay", "reject", "sweep", "break", "retest")
FIELDS = (
    "side",
    "trigger_s",
    "entry_s",
    "entry",
    "exit_s",
    "exit",
    "stop",
    "target",
    "stop_trigger_s",
    "target_trigger_s",
    "reason",
    "gross",
)


def _segment(day, s):
    if day < "2021-06-28" and s < 81000:
        return 0, 80100
    return (81000 if day < "2021-06-28" else 0), 82800


def single(day, t, p, i, lo, hi, price, d, atr, plan, delay):
    """One scalar path. No reaction detector, vectorized simulator or stored triggers."""
    s = t[i]
    begin, end = _segment(day, s)
    risk = max(3.0, ceil(8 * atr) / 4)
    side = d if plan in ("break", "retest") else -d
    row = dict.fromkeys(FIELDS)
    row.update(side=side, trigger_s=s if plan == "touch" else None)

    def finish(now, reason, mark=None):
        gross = 0.0 if row["entry"] is None else None
        if mark is not None:
            gross = 5 * side * (mark - row["entry"])
        row.update(exit_s=now, exit=mark, reason=reason, gross=gross)
        return row

    # Measure the last uninterrupted run of the contact price, including
    # earlier observations. A pause or outage starts a new freshness clock.
    last = moved = s
    prev = p[i]
    for j in range(i - 1, -1, -1):
        if t[j] < begin or moved - t[j] > 10 or p[j] != prev:
            break
        moved = t[j]

    # Rotate the approach so that an accepted break always goes upward.
    near, far = sorted((d * lo, d * hi))
    peak = d * prev
    accepted = released = False
    pullback = anchor = None
    run = count = 0
    since = s
    expiry = end if plan == "delay" else s + 240
    due = s + (1800 if plan in ("break", "retest") else 900 if plan == "sweep" else 600)
    best = 0.0
    pending = reason = None
    for j in range(i + 1, len(t)):
        now, mark = t[j], p[j]
        if now >= end:
            break
        if row["trigger_s"] is None and now > expiry:
            return finish(expiry, "skip")
        frozen = now - moved >= 180
        if frozen and mark == prev:
            continue
        if frozen or now - last > 10 or abs(mark - prev) > 0.005 * prev:
            if row["entry"] is None:
                return finish(now, "cancel")
            return finish(now, "gap", mark)
        if mark != prev:
            moved = now
        last, prev = now, mark

        if row["trigger_s"] is None:
            if plan == "delay":
                if now >= s + 30:
                    row["trigger_s"] = now
                continue
            q = d * mark
            peak = max(peak, q)
            if plan == "sweep" and peak > far and q < near:
                row["trigger_s"] = now
                anchor = d * (peak + 0.25)
                continue

            if accepted:
                if q - far >= max(0.75, atr):
                    released = True
                if pullback is not None:
                    pullback = min(pullback, q)
                elif released and near <= q <= far:
                    pullback = q

            direction = 1 if q > far else -1 if q < near else 0
            if direction != run:
                since, count, run = now, 0, direction
            count += 1
            if not run or count < 5 or now < since + 18:
                continue
            extension = q - far if run > 0 else near - q
            if extension < max(0.5, atr / 2):
                continue
            if run > 0 and accepted and pullback is None:
                continue
            if extension > max(1.5, atr * 1.75):
                return finish(now, "skip")
            if run < 0:
                if plan != "reject" or peak < d * price:
                    return finish(now, "skip")
            elif accepted:
                if plan != "retest":
                    return finish(now, "skip")
                anchor = d * (pullback - 0.25)
            else:
                accepted = True
                released = q - far >= max(0.75, atr)
                if plan == "sweep":
                    return finish(now, "skip")
                if plan == "retest":
                    expiry = now + 720
                    continue
                if plan == "reject":
                    continue
                anchor = d * (far - 0.25)
            if now - moved >= 30:
                return finish(now, "skip")
            row["trigger_s"] = now
            continue

        if row["entry"] is None:
            if now < row["trigger_s"] + delay:
                continue
            stop = mark - side * risk
            if anchor is not None and side * (anchor - stop) > 0:
                stop = anchor
            multiple = {"sweep": 1.5, "break": 3, "retest": 2}.get(plan)
            target = mark + side * ceil(4 * multiple * risk) / 4 if multiple else None
            row.update(entry_s=now, entry=mark, stop=stop, target=target)

        if pending is not None and pending <= min(now, due):
            return finish(now, reason, mark)
        if now >= due:
            return finish(now, "time", mark)
        if pending is not None:
            continue

        signed = side * (mark - row["entry"])
        best = max(best, signed)
        trailing = plan == "break" and best >= risk
        if trailing:
            stop = row["entry"] + side * (best - risk)
        if side * (mark - stop) <= 0:
            row["stop_trigger_s"] = now
            reason = "trail" if trailing else "stop"
        elif target is not None and side * (mark - target) >= 0:
            row["target_trigger_s"] = now
            reason = "target"
        else:
            continue
        pending = now + delay // 2

    if row["trigger_s"] is None and expiry < end:
        return finish(expiry, "skip")
    return finish(end, "cancel" if row["entry"] is None else "unresolved")


def check(job):
    """Reopen raw marks and compare all path fields. Only emit counts."""
    import duckdb

    from tools.m5_exit_check import observations

    year, kind = job
    controls = kind == "controls"
    totals = json.loads((STORE / f"{year}.json").read_text())
    expected = (
        sum(totals.get(b, 0) for b in ("cash", "shadow", "put", "strike"))
        if controls
        else totals["usable"]
    )
    name = f"{year}-{kind}"
    columns = ["date", "s", "d", "price", "lo", "hi", "mark", "atr", "pts"]
    if controls:
        columns.append("book")
    runs = []
    for prefix, delay in (("", 6), ("slow_", 12)):
        for plan in ("touch",) if controls else PLANS:
            runs.append((plan, delay, len(columns)))
            columns.extend(f"{prefix}{plan}_{field}" for field in FIELDS)
    projection = ", ".join(f'"{key}"' for key in columns)
    order = "date, s, book" if controls else "date, s"
    n = 0
    last_day = previous = None
    with duckdb.connect(config={"threads": 1}) as db:
        cursor = db.execute(
            f"SELECT {projection} FROM read_parquet(?) ORDER BY {order}",
            [str(STORE / f"{name}.parquet")],
        )
        while batch := cursor.fetchmany(1024):
            for row in batch:
                day, s, d, price, lo, hi, mark, atr, pts = row[:9]
                key = (day, s, row[9]) if controls else (day, s)
                if previous is not None and key <= previous:
                    raise ValueError(f"Duplicate or out-of-order contact in {name} at {key}")
                previous = key
                if day != last_day:
                    if year != "seconds" and not day.startswith(f"{year}-"):
                        raise ValueError(f"Unexpected date in {name} at {key}")
                    t, p = observations(day, year == "seconds")
                    last_day = day
                i = bisect_left(t, s)
                if i == len(t) or t[i] != s or p[i] != mark:
                    raise ValueError(f"Misaligned mark in {name} at {key}")
                if (
                    d not in (1, -1)
                    or not lo <= mark <= hi
                    or not lo <= price <= hi
                    or any(v <= 0 or v % 0.25 for v in (lo, hi, price))
                    or not isfinite(atr)
                    or atr <= 0
                    or pts != max(3, ceil(8 * atr) / 4)
                    or pts > 20
                    or _segment(day, s)[1] - s < 1845
                ):
                    raise ValueError(f"Invalid contact geometry in {name} at {key}")
                for plan, delay, offset in runs:
                    out = single(day, t, p, i, lo, hi, price, d, atr, plan, delay)
                    for k, field in enumerate(FIELDS, offset):
                        if out[field] != row[k]:
                            raise ValueError(f"Mismatch in {name} at {key} for {columns[k]}")
                n += 1
    if n != expected:
        raise ValueError(f"Unexpected row count in {name}: {n} != {expected}")
    paths = n * len(runs)
    return name, Counter(contacts=n, paths=paths, fields=paths * len(FIELDS))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--years", nargs="+", required=True, choices=[*map(str, range(2020, 2027)), "seconds"]
    )
    cli.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = cli.parse_args()
    jobs = []
    for year in dict.fromkeys(args.years):
        jobs.append((year, "events"))
        if year != "seconds":
            jobs.append((year, "controls"))
    counts = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name, result in pool.map(check, jobs):
            counts.update(result)
            print(name, dict(result), flush=True)
    print(json.dumps(dict(mismatches=0, checked=counts), sort_keys=True))


if __name__ == "__main__":
    main()
