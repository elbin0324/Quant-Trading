"""Fixed, minute-only ES sensitivity check with one MES contract. See docs/m3-minute.md."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from quant.m2_sim import sessions
from quant.m3_levels import TICK, Levels

START = "2019-05-06"
END = "2026-07-31"
REPLICATION_END = "2019-12-30"
FEE_CENTS = 372
TICK_CENTS = 125
HOLD = 5
LAG = 1


@dataclass(slots=True)
class Trial:
    minute: int
    kind: str
    side: int
    source: str
    level: float
    entry: float | None = None
    exit: float | None = None

    def key(self):
        return self.minute, self.kind, self.side

    def gross_cents(self):
        return round((self.exit - self.entry) / TICK) * self.side * TICK_CENTS


def focus(zones, prev, atr):
    """Commit to a single nearby zone before seeing any prices from the test minute."""
    best = selected = None
    for zone in zones:
        if zone.strength < 3:
            continue
        distance = max(prev - zone.hi, zone.lo - prev)
        if TICK <= distance <= 1.5 * atr:
            rank = (-zone.strength, distance, zone.primary, zone.price)
            if best is None or rank < best:
                best = rank
                selected = zone, 1 if prev > zone.hi else -1
    return selected


def classify(choice, m, o, h, low, c):
    """Require the open on the approach side and a reach into the frozen band."""
    zone, defense = choice
    if defense == 1:
        if not low <= zone.hi < o:
            return None
    elif not o < zone.lo <= h:
        return None
    if zone.lo <= c <= zone.hi:
        return None
    side = 1 if c > zone.hi else -1
    kind = "rejection" if side == defense else "acceptance"
    return Trial(m, kind, side, zone.primary, zone.price)


def replay(bars):
    """An interruption leaves an unfilled request cancelled or an open trial unresolved."""
    trials = []
    last = -2
    counted = 0
    for minute, o, h, low, c, v in bars:
        m = int(minute)
        if not last < m < 1380 or m < 0 or minute != m:
            raise ValueError("Out-of-order or invalid minute")
        if 1335 <= m < 1350:
            continue
        limit = 1335 if m < 1335 else 1380
        if m != last + 1:
            levels = Levels()
            choice = pending = None
        last = m
        counted += 1
        if pending is not None:
            if m == pending.minute + LAG:
                pending.entry = c
            elif m == pending.minute + LAG + HOLD:
                pending.exit = c
                pending = None
        elif choice is not None:
            pending = classify(choice, m, o, h, low, c)
            if pending is not None:
                trials.append(pending)
        # Only now can this minute's high, low, close and volume affect the map.
        levels.push(m, o, h, low, c, v)
        choice = None
        if pending is None and m + 1 + LAG + HOLD < limit:
            choice = focus(levels.zones(), c, levels.atr)
    return counted, trials


def summarize(trials):
    gross = [t.gross_cents() for t in trials if t.exit is not None]
    cancelled = sum(t.entry is None for t in trials)
    n = len(gross)
    net = sum(gross) - n * FEE_CENTS
    return dict(
        signals=len(trials),
        cancelled=cancelled,
        unresolved=len(trials) - cancelled - n,
        trades=n,
        wins=sum(g > FEE_CENTS for g in gross),
        gross=sum(gross) / 100,
        costs=n * FEE_CENTS / 100,
        net=net / 100,
        mean_net=round(net / (100 * n), 4) if n else None,
    )


def period(days):
    trials = [t for n, items in days.values() for t in items]
    return dict(
        first=min(days),
        last=max(days),
        scheduled=len(days),
        observed=sum(n > 0 for n, _ in days.values()),
        minutes=sum(n for n, _ in days.values()),
        rejection=summarize([t for t in trials if t.kind == "rejection"]),
        acceptance=summarize([t for t in trials if t.kind == "acceptance"]),
        total=summarize(trials),
    )


def study(folder, end):
    days = {}
    digest = hashlib.sha256()
    for day in sessions(START, end):
        path = folder / (day + ".npy")
        if not path.is_file():
            days[day] = (0, [])
            continue
        bars = np.load(path, allow_pickle=False)
        if bars.ndim != 2 or bars.shape[1] != 6 or not np.isfinite(bars).all():
            raise ValueError(f"Invalid source rows in {path}")
        digest.update(day.encode())
        digest.update(bars.tobytes())
        days[day] = replay(bars.tolist())
        if len(days) % 250 == 0:
            print(folder.name, day, len(days), "scheduled days processed", flush=True)
    if not any(n for n, _ in days.values()):
        raise ValueError(f"No bars in {folder}")
    return days, digest.hexdigest()


def compare(primary, dated):
    aligned = {day: primary[day] for day in dated}
    match = same_level = same_payoff = 0
    for day, (_, others) in dated.items():
        by_signal = {t.key(): t for t in aligned[day][1] if t.exit is not None}
        for other in others:
            main = by_signal.get(other.key())
            if main is not None and other.exit is not None:
                match += 1
                same_level += (main.source, main.level) == (other.source, other.level)
                same_payoff += main.gross_cents() == other.gross_cents()
    return dict(
        m3bars=period(aligned),
        m3_2019=period(dated),
        same_date_minute_type_direction=match,
        also_same_primary_and_price=same_level,
        also_same_net=same_payoff,
    )


def run(data):
    primary, digest = study(data / "m3bars", END)
    annual = {}
    for year in sorted({d[:4] for d in primary}):
        annual[year] = period({d: v for d, v in primary.items() if d.startswith(year)})
    dated, dated_digest = study(data / "m3_2019", REPLICATION_END)
    return dict(
        delay_minutes=LAG,
        hold_minutes=HOLD,
        cost_usd=FEE_CENTS / 100,
        usd_per_point=TICK_CENTS / 100 / TICK,
        input_sha256=dict(m3bars=digest, m3_2019=dated_digest),
        m3bars=period(primary),
        annual=annual,
        replication_2019=compare(primary, dated),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/m3minute.json"))
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a fresh output path")
    results = run(args.data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as f:
        json.dump(results, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(results["m3bars"], indent=2))
