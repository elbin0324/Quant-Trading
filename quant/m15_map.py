"""Freeze competing ES maps and compare independent simulated MES accounts."""

import hashlib
import json
import math
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .m15_map_account import Book, paired
from .m15_map_signal import detect

SOURCES = ("price", "exposure")
SESSION = {"date", "start_s", "end_s", "es_contract", "mes_contract"}
CLOCKS = {"s", "es_s", "mes_s", "es_received_s", "mes_received_s"}
ZONE = ZoneInfo("America/New_York")


def _timestamp(text):
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError("Expected a UTC timestamp ending in Z")
    return datetime.fromisoformat(text)


def _price(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0 and x % 0.25 == 0


def _clock(window, field):
    day = date.fromisoformat(window["date"])
    # Session second zero is 18:00 Eastern on the preceding calendar date.
    return datetime.combine(day, time(), ZONE) + timedelta(seconds=window[field] - 21600)


def _check_order(prev, w):
    if _clock(w, "start_s") <= _clock(prev, "end_s"):
        raise ValueError("Overlapping or out-of-order windows")
    if prev["date"] == w["date"] and prev["es_contract"] != w["es_contract"]:
        raise ValueError("Cannot change contracts within a session")


def _validate(windows, registered):
    if not isinstance(windows, list) or not windows:
        raise ValueError("Expected a nonempty ordered list of paired windows")
    prev = None
    for w in windows:
        if not isinstance(w, dict) or w.keys() != SESSION.union(SOURCES):
            raise ValueError("Expected contract, session, price and exposure maps")
        day = date.fromisoformat(w["date"])
        if (
            w["date"] != day.isoformat()
            or day.weekday() >= 5
            or type(w["start_s"]) is not int
            or type(w["end_s"]) is not int
            or not 0 <= w["start_s"] < w["end_s"] < 82800
            or registered >= _clock(w, "start_s")
        ):
            raise ValueError("Expected a future 18:00–17:00 Eastern futures session window")
        if (
            not isinstance(w["es_contract"], str)
            or not re.fullmatch(r"ES[HMUZ][0-9]{4}", w["es_contract"])
            or w["mes_contract"] != "M" + w["es_contract"]
        ):
            raise ValueError("Expected ES and MES with the same quarterly expiry")
        contract = w["es_contract"]
        month = 3 * ("HMUZ".index(contract[2]) + 1)
        if (int(contract[3:]), month) < (day.year, day.month):
            raise ValueError("The registered contract month has already passed")
        if prev is not None:
            _check_order(prev, w)
        for source in SOURCES:
            m = w[source]
            if not isinstance(m, dict) or m.keys() != {"source", "published", "received", "levels"}:
                raise ValueError("Missing map provenance")
            levels = m["levels"]
            if (
                not isinstance(m["source"], str)
                or not m["source"].strip()
                or not _timestamp(m["published"]) <= _timestamp(m["received"]) <= registered
                or not isinstance(levels, list)
                or len(levels) != 3
                or not all(_price(x) for x in levels)
                or not levels[0] < levels[1] < levels[2]
            ):
                raise ValueError("Expected available, ordered ES nodes with a source")
        if w["price"]["source"].strip() == w["exposure"]["source"].strip():
            raise ValueError("Use separately identified map sources")
        prev = w


def _digest(plan):
    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def freeze(windows, *, now=None):
    """The CLI uses the current UTC clock. Inject a clock only for tests."""
    now = now or datetime.now(UTC)
    _validate(windows, now)
    plan = dict(registered=now.astimezone(UTC).isoformat().replace("+00:00", "Z"), windows=windows)
    return dict(**plan, sha256=_digest(plan))


def _quotes(window, tape):
    if not isinstance(tape, dict) or tape.keys() != SESSION.union({"quotes"}):
        raise ValueError("Expected one observed quote list per paired window")
    if any(window[key] != tape[key] for key in SESSION):
        raise ValueError("Mismatched session, clock or dated contract")
    quotes = tape["quotes"]
    if not isinstance(quotes, list):
        raise ValueError("Use an empty list for missing coverage")
    prev = window["start_s"] - 1
    prefix = 0
    for row in quotes:
        if (
            not isinstance(row, dict)
            or row.keys() != CLOCKS.union({"es", "bid", "ask"})
            or any(type(row[k]) is not int or row[k] != row["s"] for k in CLOCKS)
            or not prev < row["s"] <= window["end_s"]
            or not all(_price(row[k]) for k in ("es", "bid", "ask"))
            or row["bid"] > row["ask"]
        ):
            raise ValueError("Expected ordered, synchronized ES trades and MES bid/ask snapshots")
        if row["s"] == window["start_s"] + prefix:
            prefix += 1
        prev = row["s"]
    return quotes, prefix


def _registered(receipt):
    if not isinstance(receipt, dict) or receipt.keys() != {"registered", "windows", "sha256"}:
        raise ValueError("Expected a registration receipt")
    plan = {k: receipt[k] for k in ("registered", "windows")}
    if receipt["sha256"] != _digest(plan):
        raise ValueError("Changed registered plan")
    windows = plan["windows"]
    _validate(windows, _timestamp(plan["registered"]))
    return windows


def replay(receipt, tapes, *, now=None):
    """An empty tape is explicit missing coverage. Neither strategy may fill across it."""
    now = now or datetime.now(UTC)
    receipts = receipt if isinstance(receipt, list) else [receipt]
    windows = []
    for item in receipts:
        block = _registered(item)
        if windows:
            # Independently frozen windows must also form a valid joint calendar.
            _check_order(windows[-1], block[0])
        windows.extend(block)
    if not windows:
        raise ValueError("Expected at least one receipt")
    if now < _clock(windows[-1], "end_s") + timedelta(seconds=1):
        raise ValueError("Cannot replay a future or unfinished window")
    if not isinstance(tapes, list) or len(tapes) != len(windows):
        raise ValueError("Supply one observation list for every registered window")
    accounts = {
        case: {k: Book(stress=case == "stress") for k in SOURCES} for case in ("normal", "stress")
    }
    decisions = []
    for w, tape in zip(windows, tapes, strict=True):
        quotes, prefix = _quotes(w, tape)
        audit = dict(
            date=w["date"],
            start_s=w["start_s"],
            end_s=w["end_s"],
            observed=len(quotes),
            continuous=prefix,
        )
        for k in SOURCES:
            event = (
                detect(quotes[:prefix], w[k]["levels"])
                if prefix
                else dict(status="missing", s=None)
            )
            audit[k] = event
            for books in accounts.values():
                account = books[k]
                account.start(w["date"], w["start_s"], w["end_s"])
                for row in quotes:
                    signal = event if row["s"] == event["s"] else None
                    account.step(row, signal)
                account.finish()
        decisions.append(audit)
    return dict(
        registration=[item["sha256"] for item in receipts],
        decisions=decisions,
        **{name: paired(**books) for name, books in accounts.items()},
    )
