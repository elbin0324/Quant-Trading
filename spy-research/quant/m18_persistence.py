"""How much of a same-second ES minus MES discrepancy survives the order delay?"""

from collections import Counter
from datetime import date
from itertools import pairwise

END = 82_800
DELAYS = (0, 6, 12)
FEES = (122, 372, 622)
TICK_CENTS = 125
STATES = ("persistent", "reset", "interrupted", "other", "no_es", "no_mes", "outside")


def _check(day, marks):
    if date.fromisoformat(day).isoformat() != day or not marks:
        raise ValueError("Expected a dated, nonempty series")
    for t, tick in marks.items():
        if type(t) is not int or not 1 <= t <= END or (tick is not None and type(tick) is not int):
            raise ValueError("Expected session seconds and signed integer ticks")


def blocks(day, marks):
    """Retain gap structure and signed tick differences without either price series."""
    _check(day, marks)
    start, terms = 0, []
    for t, tick in sorted(marks.items()):
        if t != start + len(terms):
            if terms:
                yield day, start, " ".join(terms)
            start, terms = t, []
        terms.append("x" if tick is None else str(tick))
    yield day, start, " ".join(terms)


def unpack(rows):
    days = {}
    previous, last = "", 0
    for day, start, ticks in rows:
        s = int(start)
        parts = ticks.split()
        if day < previous or (day == previous and s <= last + 1) or not parts:
            raise ValueError("Expected ordered maximal ES blocks")
        marks = days.setdefault(day, {})
        for t, tick in enumerate(parts, s):
            marks[t] = None if tick == "x" else int(tick)
        previous, last = day, s + len(parts) - 1
    for day, marks in days.items():
        _check(day, marks)
    return days


def _classify(t, u, marks, starts):
    if u > END:
        return "outside"
    if u not in marks:
        return "no_es"
    if marks[u] is None:
        return "no_mes"
    if marks[t] * marks[u] <= 0:
        return "other"
    if starts[t] == starts[u]:
        return "persistent"
    if any(marks.get(s) is None for s in range(t + 1, u)):
        return "interrupted"
    return "reset"


def _opportunities(peaks):
    # Costs are charged once per run. An oracle can decline a nonpositive surplus.
    cents = [v * TICK_CENTS for v in peaks.values()]
    fees = {}
    for fee in FEES:
        positive = sum(v > fee for v in cents)
        surplus = sum(max(0, v - fee) for v in cents)
        fees[f"{fee / 100:.2f}"] = dict(
            positive=positive,
            surplus=surplus / 100,
            dates=int(positive > 0),
            in_band=int(1 <= positive <= 3),
        )
    return dict(eligible=len(peaks), gross=sum(cents) / 100, fees=fees)


def profile(day, marks):
    """Missing ES has no key. Missing MES has a key with no value. Zero is parity."""
    _check(day, marks)
    paired = sorted(t for t, b in marks.items() if b is not None)
    gaps = [u - t - 1 for t, u in pairwise(paired) if u != t + 1]
    starts = {}
    for t in paired:
        value = marks[t]
        if value:
            same = t - 1 in starts and value * marks[t - 1] > 0
            starts[t] = starts[t - 1] if same else t
    out = dict(
        es=len(marks),
        paired=len(paired),
        gaps=len(gaps),
        missing_between=sum(gaps),
        nonzero=len(starts),
        runs=len(set(starts.values())),
        max_age=max((t - start for t, start in starts.items()), default=0),
        lookahead={},
        strict={},
        endpoints={},
    )
    for delay in DELAYS:
        strict, relaxed = {}, {}
        labels = Counter()
        for t in starts:
            u = t + delay
            state = _classify(t, u, marks, starts)
            labels[state] += 1
            if state in ("persistent", "reset", "interrupted"):
                # A reset can move the candidate to a later run. Never reuse a fill run.
                run, size = starts[u], abs(marks[u])
                relaxed[run] = max(relaxed.get(run, 0), size)
                if state == "persistent":
                    strict[run] = max(strict.get(run, 0), size)
        out["lookahead"][str(delay)] = {k: labels[k] for k in STATES}
        out["strict"][str(delay)] = _opportunities(strict)
        out["endpoints"][str(delay)] = _opportunities(relaxed)
    return out


def _aggregate(rows):
    """Only the maximum run age is non-additive. USD values have cent precision."""
    first = rows[0]
    if type(first) is dict:
        return {
            k: max(d[k] for d in rows) if k == "max_age" else _aggregate([d[k] for d in rows])
            for k in first
        }
    if type(first) is int:
        return sum(rows)
    return sum(round(v * 100) for v in rows) / 100


def study(days):
    if not days:
        raise ValueError("No session records")
    daily = {day: profile(day, marks) for day, marks in sorted(days.items())}
    return dict(days=daily, all=_aggregate(list(daily.values())))
