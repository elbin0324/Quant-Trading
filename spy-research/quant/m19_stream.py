"""Read-only ES Last and MES top-of-book frames and causal V15 first visits."""

import csv
from datetime import UTC, timedelta
from itertools import tee
from zoneinfo import ZoneInfo

import numpy as np

from . import m5_quality, m12_swing, m13_signal
from .m4_quotes import STEP, observations, positive
from .m5_exits import eligible
from .m19 import Frame, Watch

EASTERN = ZoneInfo("America/New_York")
OFFSET = timedelta(hours=6)
FRESH = 2 * STEP


def _clock(start):
    """Map the start of a UTC second to its ending boundary since the 18:00 ET open."""
    local = start.replace(tzinfo=UTC).astimezone(EASTERN).replace(tzinfo=None) + OFFSET
    s = 3600 * local.hour + 60 * local.minute + local.second + 1
    if local.weekday() >= 5 or s >= 82800:
        return None
    return local.date().isoformat(), s


def _packets(stream):
    """Preserve the already validated sizes without buffering an entire input file."""
    records, sizes = tee(csv.reader(stream, strict=True))
    next(sizes, None)
    for (recv, wire, symbol, prices), row in zip(observations(records), sizes, strict=True):
        if symbol == "ES":
            yield recv, wire, symbol, (*prices, positive(row[10]))
        else:
            yield recv, wire, symbol, (*prices, positive(row[7]), positive(row[8]))


def load(stream):
    """One capture, sampled by receipt. An incomplete final second never becomes a frame."""
    result = {}
    current = slot = None
    es, volume = None, 0
    quote = (None, None, 0, 0)
    for recv, wire, symbol, values in _packets(stream):
        start = recv.replace(microsecond=0)
        if current != start:
            if current is not None and slot is not None:
                day, s = slot
                frames = result.setdefault(day, [])
                frames.append(Frame(s, es, volume, *quote))
                # A later receipt establishes which intervening seconds have closed.
                # Skip the maintenance hour and dates with no capture at all.
                until = min(82800, s + int((start - current).total_seconds()))
                frames.extend(Frame(i) for i in range(s + 1, until))
            current, slot = start, _clock(start)
            es, volume = None, 0
            quote = (None, None, 0, 0)
        if not timedelta(0) <= start + STEP - wire <= FRESH:
            continue
        if symbol == "ES":
            es, size = values
            volume += size
        else:
            quote = values
    return result


def watches(day, frames):
    """Initial, open V15 contacts. No auxiliary minute archive or future crossing is used."""
    if day not in m5_quality._full_days(day[:4]) or m5_quality.roll_window(day):
        return []
    ticks = []
    for i, frame in enumerate(frames):
        if type(frame.s) is not int or not 1 <= frame.s < 82800 or frame.s != frames[0].s + i:
            raise ValueError("Expected consecutive whole session seconds")
        if frame.es is not None:
            if type(frame.es) is not int or frame.es <= 0:
                raise ValueError("Expected positive ES ticks")
            ticks.append((frame.s, frame.es))
    if not ticks:
        return []
    t, price = np.asarray(ticks, dtype=np.int64).T
    p = price / 4
    start, _, atr = m12_swing._history(day, t, p)
    # V15 uses V13's contact geometry with V12's causal range history.
    contacts = list(m13_signal._contacts(p, start, atr))
    if not contacts:
        return []
    idx = np.asarray([c[0] for c in contacts], dtype=int)
    # 'pending' means all local checks passed. The optional historical bar comparison
    # is deliberately unavailable here. Never inspect the filesystem for it.
    quality = m5_quality._local(day, t, p, idx)
    result = []
    for (i, d, _, pivot, height, _), state in zip(contacts, quality, strict=True):
        s = int(t[i])
        b = int(np.ceil(2 * height))
        if state == "pending" and eligible(day, s, 30) and abs(price[i] - price[pivot]) < b:
            result.append(Watch(day, s, int(d), int(price[pivot]), b))
    return result
