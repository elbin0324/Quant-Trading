"""V24. Fixed sweep times and review eligibility on the original and alternate ES series."""

from pathlib import Path

import numpy as np

from . import m21_clock
from .m2_sim import read
from .m5_exits import _continuous, _last_move, end
from .m12_execution import _tape
from .m23_events import TOLERANCE, WAIT

TAPES = ("original", "full", "thin")


def _observation(day, t, p, s, d):
    """First review mark, independently of whether an order is still open."""
    i, j = t.searchsorted([s, s + WAIT])
    if i == len(t) or t[i] != s:
        raise ValueError("Missing matched sweep mark")
    if j == len(t) or t[j] > s + WAIT + TOLERANCE:
        return None
    # No later recovery mark can restore eligibility at this review.
    t, p = t[: j + 1], p[: j + 1]
    cut, _ = _continuous(t, p, i, j + 1, _last_move(day, t, p, i), end(day, s))
    return dict(
        at=int(t[j]),
        continuous=bool(j < cut),
        move_ticks=int(d * (p[j] - p[i]) * 4),
    )


def _observe(data, report):
    for day, (source, count) in m21_clock._calendar().items():
        rows = [r for r in report["contacts"] if r["date"] == day and r["support"] == "matched"]
        if not rows:
            continue
        original = read(data / "m2" / f"{day}.npy")
        full = m21_clock._seconds(data, day, source, count)
        thin = full[np.isin(full[:, 0], original[:, 0])]
        tapes = tuple(map(_tape, (original, full, thin)))
        for row in rows:
            row["reviews"] = {
                name: _observation(day, t, p, row["s"], row["d"])
                for name, (t, p) in zip(TAPES, tapes, strict=True)
            }


def _gain(case, review):
    """Review gain in ticks only for a filled, uncommitted, uninterrupted runner."""
    if review is None or not review["continuous"]:
        return None
    at, entry, trigger = review["at"], case["entry_s"], case["trail"]["trigger_s"]
    if entry is None or case["entry_gap"] or entry >= at or (trigger is not None and trigger <= at):
        return None
    return review["move_ticks"] - case["lag_ticks"]


def _compare(rows, delay, reference):
    observed = paired = changed_time = full_only = other_only = full_n = other_n = 0
    gain = []
    for row in rows:
        case = next(c for c in row["paths"] if c["side"] == row["d"] and c["delay"] == delay)
        a, b = row["reviews"]["full"], row["reviews"][reference]
        full_n += a is not None
        other_n += b is not None
        if a is not None and b is not None:
            observed += 1
            changed_time += a["at"] != b["at"]
        left, right = _gain(case["full"], a), _gain(case[reference], b)
        if left is not None and right is not None:
            paired += 1
            gain.append(left - right)
        else:
            full_only += left is not None
            other_only += right is not None
    return dict(
        contacts=len(rows),
        full_observed=full_n,
        reference_observed=other_n,
        both_observed=observed,
        time_changed=changed_time,
        both_eligible=paired,
        full_only_eligible=full_only,
        reference_only_eligible=other_only,
        neither_eligible=len(rows) - paired - full_only - other_only,
        gain_changed=sum(v != 0 for v in gain),
        sum_abs_ticks=sum(map(abs, gain)) if gain else None,
        delta_ticks=sum(gain) if gain else None,
    )


def _summary(report, events):
    dates = {d["date"] for d in report["dates"]}
    group = events[events.date.isin(dates)].sort_values(["date", "s"])
    matched = []
    reached = 0
    for event, row in zip(group.itertuples(), report["contacts"], strict=True):
        distance = event.d * (event.mark - event.level_tick)
        if (
            (event.date, event.s) != (row["date"], row["s"])
            or row["full_side"] != event.d
            or not np.isfinite([event.level_tick, event.band]).all()
            or event.level_tick % 1
            or event.band % 1
            or event.band < 2
            or distance < event.band
        ):
            raise ValueError("Invalid outward sweep decision")
        if row["support"] != "matched":
            if "reviews" in row:
                raise ValueError("Review evidence without a matching sweep second")
            continue
        reached += int(distance + event.d * row["decision_delta_ticks"] >= event.band)
        matched.append(row)
        if set(row["reviews"]) != set(TAPES):
            raise ValueError("Missing review clock")
        for mark in row["reviews"].values():
            if mark is not None and (
                type(mark["at"]) is not int
                or not WAIT <= mark["at"] - row["s"] <= WAIT + TOLERANCE
                or type(mark["continuous"]) is not bool
                or type(mark["move_ticks"]) is not int
            ):
                raise ValueError("Invalid review observation")
        full, thin = row["reviews"]["full"], row["reviews"]["thin"]
        if thin is not None and (
            full is None
            or full["at"] > thin["at"]
            or (full["at"] == thin["at"] and full["move_ticks"] != thin["move_ticks"])
        ):
            raise ValueError("Thinned review is inconsistent with the full tape")
    return dict(
        breach=dict(contacts=len(group), matched=len(matched), reached=reached),
        review={
            str(delay): {name: _compare(matched, delay, name) for name in ("original", "thin")}
            for delay in m21_clock.DELAYS
        },
    )


def verify(report, events, scores, paths):
    """Verify original unedited paths, sweep comparisons and review calculations."""
    m21_clock.verify(report, events, scores, paths, horizon=1800)
    for key, expected in _summary(report, events).items():
        if report[key] != expected:
            raise ValueError("Inconsistent V24 clock comparison")


def audit(events, scores, paths, data=Path("data")):
    """Keep all coarse sweep decisions and the unedited standing orders on all tapes."""
    report = m21_clock.audit(events, scores, paths, data=data, horizon=1800)
    _observe(Path(data), report)
    report.update(_summary(report, events))
    return report
