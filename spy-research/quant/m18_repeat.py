"""Repeat the first-contact hold comparison on two disjoint ES tick samples."""

from . import m18_hold as hold
from .m18_basis import CASES, FEES, HORIZON

SOURCES = ("tbbo", "july")
META = (
    "quality",
    "origin_s",
    "pivot_s",
    "turn_s",
    "excursion_ticks",
    "offset_ticks",
    "trigger_s",
    "rule",
    "trigger_ticks",
)
FIELDS = ("source", *hold.FIELDS[:5], *META, *hold.FIELDS[6:])


def decode(row):
    if set(row) != set(FIELDS):
        raise ValueError("Unexpected repeat fields")
    flags = {"source", "date", "quality", "kind", "early_reason", "fixed_reason"}
    result = {}
    for k, v in row.items():
        if k in flags:
            result[k] = v
        elif not v:
            result[k] = None
        else:
            result[k] = float(v) if k.endswith("_gross") else int(v)
    return result


def validate(row, chosen):
    stamp, d, lag = row["s"], row["d"], row["delay"]
    height, offset = row["excursion_ticks"], row["offset_ticks"]
    if (
        d not in (-1, 1)
        or lag not in FEES
        or row["quality"] not in ("aligned", "unverified")
        or not 0 <= row["origin_s"] < row["pivot_s"] < row["turn_s"] < stamp <= 82800 - 1845
        or height < 12
        or abs(offset) * 2 >= height
        or row["selected"] != int((row["date"], stamp, d) in chosen)
    ):
        raise ValueError("Expected an unresolved initial contact with the original selection")
    trigger, move, rule = row["trigger_s"], row["trigger_ticks"], row["rule"]
    if trigger is None:
        if move is not None or rule is not None:
            raise ValueError("Unexpected crossing without time")
    elif not (
        stamp < trigger < 82800
        and rule in (-1, 1)
        and move is not None
        and 2 * rule * (offset + move) >= height
    ):
        raise ValueError("Invalid crossing")
    expected = hold.kind(dict(trigger=trigger, d=d, s=stamp, rule=rule), lag)
    if row["kind"] != expected:
        raise ValueError("Crossing attribution mismatch")
    early_due = stamp + HORIZON if expected == "deadline" else trigger + lag
    entry = row["entry_s"]
    if entry is not None and entry < stamp + lag:
        raise ValueError("Entry delay violated")
    for key, due in (("early", early_due), ("fixed", stamp + HORIZON)):
        reason = row[key + "_reason"]
        if (entry is None) != (reason == "cancel"):
            raise ValueError("Inconsistent cancellation")
        if entry is not None and row[key + "_s"] < entry:
            raise ValueError("Exit before entry")
        if reason == "time" and row[key + "_s"] < due:
            raise ValueError("Premature settlement")
        amount = hold.gross(d, row["entry_ticks"], row[key + "_ticks"], reason)
        if row[key + "_gross"] != amount:
            raise ValueError("Wrong directional payoff")
    if expected == "deadline" and any(
        row["early_" + k] != row["fixed_" + k] for k in ("s", "ticks", "reason")
    ):
        raise ValueError("Deadline outcomes must agree")


def sample(rows, coverage):
    dates = sorted(day for day, meta in coverage.items() if meta["status"] == "included")
    if not dates:
        raise ValueError("No included session")
    contacts = sorted(set((r["date"], r["s"], r["d"]) for r in rows))
    chosen = hold.selected(contacts)
    expected = [(*e, lag) for e in contacts for lag in FEES]
    if not {r[0] for r in contacts}.issubset(dates) or expected != [
        (r["date"], r["s"], r["d"], r["delay"]) for r in rows
    ]:
        raise ValueError("Unexpected dates, duplicate keys, or missing scenarios")
    for day, meta in coverage.items():
        count = sum(k[0] == day for k in contacts)
        if (
            meta["first"] != meta["instant"] + count
            or meta["instant"] < 0
            or meta["eligible"] != count
            or (meta["status"] != "included" and meta["first"] != 0)
        ):
            raise ValueError("Invalid coverage")
    for i, row in enumerate(rows):
        validate(row, chosen)
        if i % 2 and any(row[k] != rows[i - 1][k] for k in META):
            raise ValueError("Different pre-entry information across delays")
    report = dict(days=dates, coverage=coverage, contacts=len(contacts))
    for case, (lag, fee) in CASES.items():
        out = report[case] = dict(delay=lag, fee=fee / 100)
        candidates = [r for r in rows if r["delay"] == lag]
        primary = [r for r in candidates if r["selected"]]
        release = {}
        for r in primary:
            if r["s"] < release.get(r["date"], 0):
                raise ValueError("Actual release overlaps reserved window")
            release[r["date"]] = max(r["early_s"], r["fixed_s"])
        for key, pool in (("selected", primary), ("all", candidates)):
            out[key] = hold.summarize(pool, fee, dates)
            prefix = "selected_" if key == "selected" else ""
            for kind in ("target", "stop", "deadline"):
                out[prefix + kind] = hold.summarize(
                    [r for r in pool if r["kind"] == kind], fee, dates
                )
    return report


def study(rows, coverage, ticks):
    if any(row["source"] not in SOURCES for row in rows):
        raise ValueError("Unknown ES archive")
    result = {}
    for source in SOURCES:
        observations = ticks[source]["days"]
        if set(observations) != set(coverage[source]):
            raise ValueError("Incomplete calendar")
        for day, info in observations.items():
            status = "closed" if not info["scheduled"] else "roll" if info["roll"] else "included"
            actual = coverage[source][day]
            if actual["status"] != status or info["usable"] != actual["marks"]:
                raise ValueError("Inconsistent session selection")
        result[source] = sample([r for r in rows if r["source"] == source], coverage[source])
    return result
