"""Privately audit Model 7 reaction clocks, market inputs and delayed paths. Emit counts only."""

import argparse
import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import ceil, cos, isclose, isfinite, pi, sin, sqrt
from pathlib import Path

import numpy as np

from quant.m3_replay import tape
from quant.m5_quality import roll_window
from quant.m6_levels import _previous
from tools.m6_paths import single as reaction
from tools.m7_context import features

DATA = Path("data")
CONTACTS = Path("artifacts/m6panels")
PANELS = Path("artifacts/m7_private")
PLANS = ("sweep", "reject", "break", "retest")
META = "s d lo hi price mark atr level quality".split()
FIELDS = "entry_s entry exit_s exit barrier_s reason gross".split()
DELAYS = (("", 6), ("slow_", 12))


def single(t, p, i, pts, delay, limit):
    """Advance a single order one observation at a time without copying the session."""
    last = moved = t[i]
    mark = p[i]
    for j in range(i - 1, -1, -1):
        if moved - t[j] > 10 or p[j] != mark:
            break
        moved = t[j]

    entry_s = entry = barrier_s = barrier = None
    exit_s, price, reason = limit, None, "cancel"
    for j in range(i + 1, len(t)):
        now, observed = t[j], p[j]
        if now >= limit:
            break
        frozen = now - moved >= 180
        if frozen and observed == mark:
            continue
        if frozen or now - last > 10 or abs(observed - mark) > 0.005 * mark:
            exit_s = now
            if entry is not None:
                reason, price = "gap", observed
            break
        if observed != mark:
            moved = now
        last, mark = now, observed
        if entry is None:
            if now >= t[i] + delay:
                entry_s, entry, reason = now, mark, "unresolved"
                due = min(now + 5400, limit - 30)
            continue
        if barrier_s is not None and barrier_s + delay // 2 <= min(now, due):
            exit_s, price, reason = now, mark, barrier
            break
        if now >= due:
            exit_s, price, reason = now, mark, "time"
            break
        if barrier_s is None and abs(mark - entry) >= pts:
            barrier_s = now
            barrier = "upper" if mark > entry else "lower"
    gross = 0.0 if entry is None else None
    if price is not None:
        gross = 5 * (price - entry)
    return dict(zip(FIELDS, (entry_s, entry, exit_s, price, barrier_s, reason, gross), strict=True))


def _prior(day):
    previous = _previous(day[:4]).get(day)
    if not previous or roll_window(previous):
        return None
    source = DATA / "m2" / f"{previous}.npy"
    if not source.is_file():
        return None
    raw = np.load(source, allow_pickle=False)
    close = raw[(raw[:, 0] >= 79020) & (raw[:, 0] < 79200)]
    if len(close) and close[-1, 0] >= 79190 and np.any(close[:, 1] != close[-1, 1]):
        return float(close[-1, 1])
    return None


class Session:
    """Use raw, bounded windows to recompute measurements at each decision."""

    def __init__(self, day, seconds, daily):
        a, _ = tape(DATA, day, seconds)
        if (
            not len(a)
            or not np.isfinite(a[:, :2]).all()
            or (np.diff(a[:, 0]) <= 0).any()
            or (a[:, 0] % 1).any()
            or a[0, 0] < 0
            or a[-1, 0] >= 82800
            or (a[:, 1] <= 0).any()
            or (a[:, 1] % 0.25).any()
        ):
            raise ValueError("Invalid raw session timestamps or ES prices")
        self.t, self.p = t, p = a[:, 0].astype(int).tolist(), a[:, 1].tolist()
        self.raw, self.daily, self.prior = a, daily, _prior(day)
        # A reaction needs 1,845 seconds. The old post-pause segment has only 1,800.
        self.limit = 80100 if day < "2021-06-28" else 82800
        self.starts = [0]
        moved, start = t[0], 0
        for j in range(1, bisect_left(t, self.limit)):
            outage = t[j] - t[j - 1] > 10 or abs(p[j] - p[j - 1]) > 0.005 * p[j - 1]
            if outage or t[j] - moved >= 180:
                start = j
            if outage or p[j] != p[j - 1]:
                moved = t[j]
            self.starts.append(start)

    def inputs(self, i, atr, d, plan, clocks):
        t, p, raw = self.t, self.p, self.raw
        now, mark, start = t[i], p[i], self.starts[i]
        out = dict(
            trigger=now,
            trigger_mark=mark,
            z_d=d,
            z_clock=now,
            z_pts=max(6, min(20, ceil(24 * atr) / 4)),
            z_minutes=min(90, (self.limit - now - 36) / 60),
            z_recent=bisect_right(clocks, now) - bisect_right(clocks, now - 1800),
            m_prior_ok=self.prior is not None,
            m_from_prior=(mark - self.prior) / atr if self.prior is not None else 0,
            m_open_hour=55800 <= now < 59400,
            m_last_hour=75600 <= now < 79200,
            m_europe=28800 <= now < 39600,
        )
        out.update({f"z_plan_{name}": name == plan for name in PLANS})
        out.update({name: value if now >= 8100 else 0 for name, value in self.daily.items()})
        for k in range(1, 4):
            angle = 2 * pi * k * now / 86400
            out[f"m_sin{k}"], out[f"m_cos{k}"] = sin(angle), cos(angle)
        for name, anchor in (("evening", 60), ("open", 55800), ("late", 57600)):
            j = bisect_left(t, anchor)
            ok = start <= j <= i and t[j] <= anchor + 10
            out[f"m_has_{name}"] = ok
            out[f"m_from_{name}"] = (mark - p[j]) / atr if ok else 0

        for lag in (60, 300, 1800, 5400):
            j = bisect_right(t, now - lag) - 1
            ok = j >= start and now - lag - t[j] <= 10
            unit = atr * sqrt(lag / 60)
            net = mark - p[j] if ok else 0
            move = net / unit
            out[f"m_valid{lag}"] = ok
            out[f"m_es{lag}"] = move
            out[f"m_eff{lag}"] = out[f"m_flow{lag}"] = out[f"m_vwap{lag}"] = 0
            out[f"m_flowok{lag}"] = False
            if ok:
                window = raw[j : i + 1]
                steps = np.diff(window[:, 1])
                out[f"m_eff{lag}"] = net / max(0.25, abs(steps).sum())
                qty = window[1:, 5]
                total = qty.sum()
                if total > 0 and (qty >= 0).all() and (qty < 50000).all():
                    out[f"m_flowok{lag}"] = True
                    out[f"m_flow{lag}"] = (np.sign(steps) @ qty) / total
                    out[f"m_vwap{lag}"] = (mark - (window[1:, 1] @ qty) / total) / unit
            for col, name in ((2, "nq"), (3, "rty"), (4, "fear")):
                # A missing lookback gives j == -1. Never read the day's final mark here.
                a, b = raw[j, col] if ok else 0, raw[i, col]
                seen = ok and a > 0 and b > 0 and isfinite(a) and isfinite(b)
                if name == "fear":
                    out[f"m_fear{lag}"] = b - a if seen else 0
                else:
                    change = (b - a) / a if seen else 0
                    seen = seen and abs(change) < 0.05
                    out[f"m_{name}ok{lag}"] = seen
                    out[f"m_{name}{lag}"] = change * mark / unit if seen else 0
            both = out[f"m_nqok{lag}"] and out[f"m_rtyok{lag}"]
            nq, rty = out[f"m_nq{lag}"], out[f"m_rty{lag}"]
            out[f"m_gap{lag}"] = (nq + rty) / 2 - move if both else 0
            out[f"m_agree{lag}"] = move if nq * move > 0 and rty * move > 0 else 0
            out[f"m_divergence{lag}"] = abs(nq - rty) if both else 0
        return out


def _load(db, source, keys):
    groups = defaultdict(list)
    columns = ", ".join(f'"{key}"' for key in keys)
    rows = db.execute(f"SELECT date, {columns} FROM read_parquet(?)", [str(source)])
    while batch := rows.fetchmany(1024):
        for row in batch:
            groups[row[0]].append(row[1:])
    return groups


def check(year):
    import duckdb

    file = PANELS / f"{year}.parquet"
    checked, errors = Counter(), Counter()
    with duckdb.connect(config={"threads": 1}) as db:
        context = [c for c in db.read_parquet(str(file)).columns if c.startswith(("m_", "z_"))]
        labels = [prefix + key for prefix, _ in DELAYS for key in FIELDS]
        keys = META + ["plan", "trigger", "trigger_mark", "r_seconds"] + context + labels
        panels = _load(db, file, keys)
        contacts = _load(db, CONTACTS / f"{year}-events.parquet", META)
    if not contacts:
        raise ValueError("Empty source panel")
    daily = features(contacts)
    for day, rows in contacts.items():
        if year != "seconds" and not day.startswith(f"{year}-"):
            raise ValueError("Unexpected source year")
        session = Session(day, year == "seconds", daily[day])
        t, p = session.t, session.p
        expected, actual = {}, {}
        checked["days"] += 1
        if len({contact[0] for contact in rows}) != len(rows):
            raise ValueError("Duplicate contact in source panel")
        for contact in rows:
            s, d, lo, hi, price, mark, atr, *_ = contact
            i = bisect_left(t, s)
            if (
                i == len(t)
                or t[i] != s
                or p[i] != mark
                or d not in (-1, 1)
                or not lo <= mark <= hi
                or not lo <= price <= hi
                or not isfinite(atr)
                or atr <= 0
                or session.limit - s < 1845
            ):
                raise ValueError("Invalid contact geometry or mark")
            checked["contacts"] += 1
            for plan in PLANS:
                trigger = reaction(day, t, p, i, lo, hi, price, d, atr, plan, 6)["trigger_s"]
                if trigger is not None and session.limit - trigger >= 1845:
                    expected[s, plan] = (trigger, contact)
        for values in panels.pop(day, []):
            row = dict(zip(keys, values, strict=True))
            key = (row["s"], row["plan"])
            if key in actual:
                errors["duplicate"] += 1
            actual[key] = row
        errors["missing"] += len(expected.keys() - actual.keys())
        errors["extra"] += len(actual.keys() - expected.keys())
        clocks = sorted(trigger for trigger, _ in expected.values())
        for key in expected.keys() & actual.keys():
            trigger, contact = expected[key]
            row = actual[key]
            s, plan = key
            i = bisect_left(t, trigger)
            inputs = dict(zip(META, contact, strict=True))
            inputs.update(session.inputs(i, inputs["atr"], inputs["d"], plan, clocks))
            inputs["r_seconds"] = trigger - s
            checked["triggers"] += 1
            checked["inputs"] += len(inputs)
            for name, value in inputs.items():
                observed = row.get(name)
                if name.startswith("m_") and observed is not None:
                    if isclose(value, observed, abs_tol=1e-10, rel_tol=1e-10):
                        continue
                if observed != value:
                    errors[name] += 1
            for prefix, delay in DELAYS:
                out = single(t, p, i, inputs["z_pts"], delay, session.limit)
                checked["paths"] += 1
                checked["fields"] += len(out)
                for name, value in out.items():
                    if row[prefix + name] != value:
                        errors[prefix + name] += 1
    errors["extra"] += sum(map(len, panels.values()))
    return dict(checked=dict(checked), mismatches=errors.total(), discrepancies=dict(+errors))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--years", nargs="+", required=True, choices=[*map(str, range(2020, 2027)), "seconds"]
    )
    cli.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = cli.parse_args()
    years = list(dict.fromkeys(args.years))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        annual = dict(zip(years, pool.map(check, years), strict=True))
    counts, errors = Counter(), Counter()
    for result in annual.values():
        counts.update(result["checked"])
        errors.update(result["discrepancies"])
    report = dict(annual=annual, checked=counts, mismatches=errors.total(), discrepancies=errors)
    print(json.dumps(report, sort_keys=True))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
