"""Measure ES/MES quote coverage on a strict UTC second clock without placing orders."""

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from math import ceil
from pathlib import Path

HEADER = "received_utc,tick_utc,symbol,expiry,con_id,bid,ask,bid_size,ask_size,last,last_size"
STEP = timedelta(seconds=1)
PRICE_MIN, PRICE_MAX = 1000, 100000  # ES and MES recorder bounds in index points


def timestamp(text, fmt):
    d = datetime.strptime(text, fmt)
    if d.strftime(fmt) != text:
        raise ValueError("Expected a canonical UTC date or time")
    return d


def positive(text, scale=1):
    """Read exact positive ticks or contracts independently of Decimal precision."""
    if type(scale) is not int or scale <= 0:
        raise ValueError("Expected a positive integer scale")
    try:
        x = Decimal(text)
        # Reject extreme exponents before constructing an integer denominator.
        if not x.is_finite() or not 0 < x < 2**31 - 1 or x.adjusted() < -len(str(scale)):
            raise ValueError("Invalid size or price")
        numerator, denominator = x.as_integer_ratio()
        ticks, remainder = divmod(numerator * scale, denominator)
        if remainder or ticks <= 0:
            raise ValueError("Expected a whole number of ticks or contracts")
        return ticks
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric field") from exc


def observations(rows, *, both_books=False):
    """Validate one capture, retaining original packet order. All dates are UTC."""
    if next(rows, None) != HEADER.split(","):
        raise ValueError("Unexpected capture header")
    last = {}
    ids = {}
    expiry = None
    previous = None
    for i, row in enumerate(rows, 2):
        if len(row) != 11:
            raise ValueError(f"Wrong column count on line {i}")
        recv, wire, symbol, date, identity, bid, ask, nb, na, price, size = row
        r = timestamp(recv, "%Y-%m-%dT%H:%M:%S.%fZ")
        t = timestamp(wire, "%Y-%m-%dT%H:%M:%SZ")
        if previous and r < previous or symbol in last and t < last[symbol]:
            raise ValueError(f"Nonmonotone clock on line {i}")
        if not -1 <= (r - t).total_seconds() <= 3:
            raise ValueError(f"Invalid source age on line {i}")
        if expiry is None:
            expiry = timestamp(date, "%Y%m%d")
        if date != expiry.strftime("%Y%m%d") or r >= expiry or expiry.month % 3:
            raise ValueError("Expected matching unexpired quarterly futures")
        contract = positive(identity)
        if ids.setdefault(symbol, contract) != contract or len(ids) != len(set(ids.values())):
            raise ValueError("Contract identity changed or reused")
        if not both_books and symbol == "ES" and not any((bid, ask, nb, na)):
            positive(size)
            values = (positive(price, 4),)
        elif (symbol == "MES" or (both_books and symbol == "ES")) and not any((price, size)):
            positive(nb)
            positive(na)
            values = (positive(bid, 4), positive(ask, 4))
            if values[0] >= values[1]:
                raise ValueError("Crossed or locked quote")
        else:
            raise ValueError(f"Invalid symbol or mixed fields on line {i}")
        previous, last[symbol] = r, t
        yield r, t, symbol, values


def distribution(hist):
    n = sum(hist.values())
    if not n:
        return None
    cumulative = 0
    result = {"mean": sum(k * v for k, v in hist.items()) / n}
    for k, v in sorted(hist.items()):
        cumulative += v
        for p in (50, 95, 99):
            if cumulative >= ceil(n * p / 100):
                result.setdefault(f"p{p}", k)
    return result


def summarize(stream):
    """At each boundary use only packets already received. Exclude the trailing partial second."""
    latest = {}
    counts = Counter()
    coverage = Counter()
    hist = {k: Counter() for k in ("spread", "buy_minus_es", "es_minus_sell")}
    boundary = None
    for r, t, symbol, values in observations(csv.reader(stream)):
        if boundary is None:
            boundary = r.replace(microsecond=0) + STEP
        if r - boundary > timedelta(days=1):
            raise ValueError("Unexpected multi-day capture gap")
        while boundary <= r:
            fresh = {
                s
                for s, (receipt, tick, _) in latest.items()
                if boundary - receipt <= STEP and timedelta(0) <= boundary - tick <= 3 * STEP
            }
            if len(fresh) == 2:
                coverage["paired"] += 1
                (es,) = latest["ES"][2]
                bid, ask = latest["MES"][2]
                hist["spread"][ask - bid] += 1
                hist["buy_minus_es"][ask - es] += 1
                hist["es_minus_sell"][es - bid] += 1
            elif fresh:
                coverage[next(iter(fresh)) + "_only"] += 1
            else:
                coverage["neither"] += 1
            boundary += STEP
        latest[symbol] = r, t, values
        counts[symbol] += 1
    total = sum(coverage.values())
    if not total:
        raise ValueError("No complete observation boundaries in capture")
    return {
        "rows": dict(counts),
        "boundaries": total,
        "paired": coverage["paired"],
        "es_only": coverage["ES_only"],
        "mes_only": coverage["MES_only"],
        "neither": coverage["neither"],
        "paired_fraction": coverage["paired"] / total,
        "ticks": {k: distribution(v) for k, v in hist.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    with args.capture.open(encoding="ascii", newline="") as stream:
        print(json.dumps(summarize(stream), indent=2))
