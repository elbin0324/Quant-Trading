"""Declare the session denominator independently of what the paper recorder saw."""

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import groupby, tee
from operator import attrgetter
from typing import TextIO

from .m2_sim import MAX_GAP
from .m2_sim import sessions as scheduled_dates
from .m4_quotes import PRICE_MAX, PRICE_MIN, STEP, observations, positive
from .m5_exits import end as segment_end
from .m5_quality import roll_window
from .m19 import Frame
from .m19 import _coverage as supplied_coverage
from .m19_fill import DELAYS
from .m19_signal import LAST_OFFSET
from .m19_stream import _clock
from .m20 import Packet

LAST = 82_799
# An entry in flight may wait 12 seconds before V19 requires the next MES
# mark. Force a restart to interrupt that order and the ten-second ES history.
RESTART = max(MAX_GAP, *DELAYS)


@dataclass
class _Segment:
    first_s: int
    last_s: int
    packets: list[Packet] = field(default_factory=list)


@dataclass
class _Source:
    number: int
    first: datetime
    last: datetime
    expiry: str
    ids: dict[str, int] = field(default_factory=dict)
    first_wire: dict[str, datetime] = field(default_factory=dict)
    last_wire: dict[str, datetime] = field(default_factory=dict)
    segments: dict[str, _Segment] = field(default_factory=dict)
    ignored: int = 0
    tail: int = 0
    watchdog_gaps: int = 0


def _read(number: int, stream: TextIO) -> _Source:
    """Complete an interval only when this same file supplies a later receipt."""
    records, original = tee(csv.reader(stream, strict=True))
    next(original, None)
    source = current = slot = None
    receipts, timed_out = {}, set()
    batch = []
    for (recv, wire, symbol, prices), row in zip(observations(records), original, strict=True):
        # observations emits exact quarter ticks. Apply the recorder's point
        # bounds to trades and both quote sides, even for a discarded tail.
        if not all(4 * PRICE_MIN <= p <= 4 * PRICE_MAX for p in prices):
            raise ValueError(f"Outside {symbol} recorder price bounds")
        if source is None:
            if not row[3].startswith("20"):
                raise ValueError("Outside recorder expiry range")
            source = _Source(number, recv, recv, row[3])
            receipts = dict.fromkeys(("ES", "MES"), recv)
        for stream_name, previous in receipts.items():
            if stream_name not in timed_out and (recv - previous).total_seconds() >= 30:
                timed_out.add(stream_name)
                source.watchdog_gaps += 1
        receipts[symbol] = recv
        timed_out.discard(symbol)
        if symbol not in source.ids:
            source.ids[symbol] = positive(row[4])
        source.first_wire.setdefault(symbol, wire)
        source.last_wire[symbol] = wire
        source.last = recv
        start = recv.replace(microsecond=0)
        if start != current:
            if slot is not None:
                day, s = slot
                # Match m19_stream.load even across a pause or absent dates.
                last = min(LAST, s + int((start - current).total_seconds()) - 1)
                if day not in source.segments:
                    source.segments[day] = _Segment(s, last)
                part = source.segments[day]
                part.last_s = last
                part.packets.extend(batch)
            current, slot = start, _clock(start)
            batch = []
            source.tail = 0
        source.tail += 1
        if slot is None:
            source.ignored += 1
            continue
        age = int((start + STEP - wire).total_seconds())
        fields = (slot[1], recv.microsecond, age, symbol, prices[0])
        if symbol == "ES":
            batch.append(Packet(*fields, positive(row[10])))
        else:
            batch.append(Packet(*fields, positive(row[7]), prices[1], positive(row[8])))
    if source is None or not source.segments:
        raise ValueError(f"Source {number} has no completed session seconds")
    return source


def _merge(sources, start, end):
    by_day = defaultdict(list)
    identities, contracts, last_wire = {}, {}, {}
    previous = None
    for source in sorted(sources, key=attrgetter("first")):
        if previous is not None and source.first <= previous:
            raise ValueError("Overlapping capture files")
        previous = source.last
        for symbol, identity in source.ids.items():
            key = (symbol, source.expiry)
            if identities.setdefault(identity, key) != key:
                raise ValueError("Contract ID reused across symbols or expiries")
            if contracts.setdefault(key, identity) != identity:
                raise ValueError("Different contract IDs for the same symbol and expiry")
            if symbol in last_wire and source.first_wire[symbol] < last_wire[symbol]:
                raise ValueError("Source clock moved backwards across captures")
        last_wire.update(source.last_wire)
        for day, part in source.segments.items():
            if not start <= day <= end:
                raise ValueError(f"Capture outside declared session dates on {day}")
            parts = by_day[day]
            if parts:
                earlier, before = parts[-1]
                if (
                    source.expiry != earlier.expiry
                    or source.ids != earlier.ids
                    or set(source.ids) != {"ES", "MES"}
                ):
                    raise ValueError("Expected matching ES and MES contracts across a restart")
                if part.first_s - before.last_s - 1 < RESTART:
                    raise ValueError(f"Restart needs at least {RESTART} empty seconds")
            parts.append((source, part))
    return by_day


def _frames(packets, last_s):
    """V19 last fresh trade and book, preserving ties and rejecting carry-forward."""
    result = []
    if not packets:
        return result
    next_s = packets[0].s
    for s, batch in groupby(packets, key=attrgetter("s")):
        result.extend(Frame(i) for i in range(next_s, s))
        trade, volume = None, 0
        quote = (None, None, 0, 0)
        for packet in batch:
            if not packet.fresh:
                continue
            if packet.symbol == "ES":
                trade = packet.price
                volume += packet.size
            else:
                quote = packet.price, packet.ask, packet.size, packet.ask_size
        result.append(Frame(s, trade, volume, *quote))
        next_s = s + 1
    result.extend(Frame(i) for i in range(next_s, last_s + 1))
    return result


def _coverage(day, scheduled, parts, frames, packets):
    roll = scheduled and roll_window(day)
    segments, gaps = [], []
    for source, part in parts:
        if segments:
            gaps.append(dict(first_s=segments[-1]["last_s"] + 1, last_s=part.first_s - 1))
        segments.append(
            dict(
                source=source.number,
                first_s=part.first_s,
                last_s=part.last_s,
                expiry=source.expiry,
                contracts=source.ids,
            )
        )
    # Preserve the original session clock and legacy 16:15–16:30 pause.
    close = segment_end(day, 0)
    expected = (LAST - (900 if close == 80100 else 0)) if scheduled else 0
    # Conservative envelope, from the first possible warmed-up instant
    # through the latest recovery. Availability here is not a count of trades.
    first, last = 60 + 1200, close - 1845 + LAST_OFFSET
    duration = last - first + 1 if scheduled and not roll else 0
    supplied = supplied_coverage(frames)
    es = mes = paired = decision_es = decision_paired = 0
    seen = {"ES": set(), "MES": set()}
    for packet in packets:
        if scheduled and segment_end(day, packet.s):
            seen[packet.symbol].add(packet.s)
    if scheduled:
        for f in frames:
            if not segment_end(day, f.s):
                continue
            x, y = f.es is not None, f.bid is not None
            es += x
            mes += y
            paired += x and y
            if duration and first <= f.s <= last:
                decision_es += x
                decision_paired += x and y
    if not scheduled:
        status = "closed"
    elif roll:
        status = "roll"
    elif not frames:
        status = "missing"
    elif paired == expected and len(segments) == 1:
        status = "complete"
    else:
        status = "partial"
    return dict(
        status=status,
        scheduled=scheduled,
        roll=roll,
        segments=segments,
        restart_gaps=gaps,
        first_s=supplied["first_s"],
        last_s=supplied["last_s"],
        expected_seconds=expected,
        packets=len(packets),
        observed_span=len(frames),
        es=supplied["es"],
        mes=supplied["mes"],
        paired=supplied["paired"],
        longest_paired_run=supplied["longest_paired_run"],
        scheduled_es=es,
        scheduled_mes=mes,
        scheduled_paired=paired,
        missing_es=expected - es,
        missing_mes=expected - mes,
        stale_only_es=len(seen["ES"]) - es,
        stale_only_mes=len(seen["MES"]) - mes,
        absent_es=expected - len(seen["ES"]),
        absent_mes=expected - len(seen["MES"]),
        decision_window=dict(
            first_s=first if duration else None,
            last_s=last if duration else None,
            expected_seconds=duration,
            es=decision_es,
            paired=decision_paired,
        ),
    )


def load(sources: list[TextIO], start: str, end: str):
    """Read completed intervals of the declared, inclusive Eastern session-date range.

    Closed days appear in coverage only. Every full day, including scheduled
    roll abstentions and days with no observations, remains in both mappings.
    """
    for day in (start, end):
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError("Expected an ISO session date YYYY-MM-DD")
    if start > end:
        raise ValueError("Declared session dates are reversed")
    full = scheduled_dates(start, end)
    if not full:
        raise ValueError("No full sessions in the declared calendar")
    files = [_read(i, stream) for i, stream in enumerate(sources, 1)]
    parts = _merge(files, start, end)
    sessions, packets, days = {}, {}, {}
    current = date.fromisoformat(start)
    scheduled = set(full)
    while True:
        day = current.isoformat()
        pieces = parts.get(day, ())
        observations_today = [p for _, part in pieces for p in part.packets]
        frames = _frames(observations_today, pieces[-1][1].last_s if pieces else 0)
        if day in scheduled:
            sessions[day], packets[day] = frames, observations_today
        days[day] = _coverage(day, day in scheduled, pieces, frames, observations_today)
        if day == end:
            break
        current += timedelta(days=1)
    if not any(sessions.values()):
        raise ValueError("No completed observations on a full scheduled session")
    groups = {
        k: [day for day, info in days.items() if info["status"] == k]
        for k in ("closed", "roll", "missing", "partial", "complete")
    }
    eligible = [d for d in full if not days[d]["roll"]]
    coverage = dict(
        start=start,
        end=end,
        scheduled=list(full),
        eligible=eligible,
        days=days,
        calendar_verified=False,
        feed_verified=False,
        coverage_complete=bool(eligible) and eligible == groups["complete"],
        sources=[
            dict(
                source=f.number,
                first_receipt_utc=f.first.isoformat() + "Z",
                last_receipt_utc=f.last.isoformat() + "Z",
                first_interval_verified=False,
                expiry=f.expiry,
                contracts=f.ids,
                discarded_tail_packets=f.tail,
                off_clock_packets=f.ignored,
                watchdog_gaps=f.watchdog_gaps,
            )
            for f in files
        ],
        **groups,
    )
    return sessions, packets, coverage
