"""Offline ES/MES displayed-price diagnostics. See docs/m6-data.md."""

import argparse
import csv
import json
from datetime import datetime
from itertools import tee
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m4_quotes import observations, positive
from tools.m5_book import BOOK_SHA, COLUMNS, LAST, NS, SNAPSHOT, TICK, check_file, streams

TBBO_SHA = "28fc7f9236431e3d205d87a98e358134d5618d3a49083b6afbbfce7d6a7743be"
# Packed, little-endian DBN v1 MBP-1 layout, including the single bid/ask pair.
TBBO = np.dtype(
    [
        ("length", "u1"),
        ("rtype", "u1"),
        ("publisher", "<u2"),
        ("instrument", "<u4"),
        ("event", "<i8"),
        ("price", "<i8"),
        ("size", "<u4"),
        ("action", "S1"),
        ("side", "S1"),
        ("flags", "u1"),
        ("depth", "u1"),
        ("recv", "<i8"),
        ("delta", "<i4"),
        ("sequence", "<u4"),
        ("bid", "<i8"),
        ("ask", "<i8"),
        ("nb", "<u4"),
        ("na", "<u4"),
        ("bid_count", "<u4"),
        ("ask_count", "<u4"),
    ]
)


def order_flow(bid, ask, nb, na):
    """Contributions at successive completed events. Positive represents net demand."""
    return (
        (bid[1:] >= bid[:-1]) * nb[1:]
        - (bid[1:] <= bid[:-1]) * nb[:-1]
        - (ask[1:] <= ask[:-1]) * na[1:]
        + (ask[1:] >= ask[:-1]) * na[:-1]
    )


def seconds(recv, bid, ask, nb, na, *, updates=True, excluded=()):
    """One row per UTC second with data. Index t uses only receipts in [t-1,t)."""
    recv, bid, ask, nb, na = (np.asarray(x, dtype=np.int64) for x in (recv, bid, ask, nb, na))
    if not len(recv) or (recv <= 0).any() or (np.diff(recv) < 0).any():
        raise ValueError("Missing quotes or invalid receipt clock")
    if ((bid <= 0) | (ask <= bid) | (nb <= 0) | (na <= 0)).any():
        raise ValueError("Bad price, spread or depth")
    end = recv // NS + 1
    # Last of tied receipts in original order. Omit the unfinished final second.
    i = np.flatnonzero(np.diff(end))
    t = end[i]
    out = pd.DataFrame(
        {
            "bid": bid[i],
            "ask": ask[i],
            "queue": (nb[i] - na[i]) / (nb[i] + na[i]),
            "age_ms": (t * NS - recv[i]) / 1e6,
        },
        index=t,
    )
    if updates:
        flow = np.r_[0, order_flow(bid, ask, nb, na).cumsum()][i]
        out["ofi"] = pd.Series(flow, index=t).diff()
    out = out.loc[~out.index.isin(excluded)].copy()
    if updates:
        out.loc[out.index.to_series().diff() != 1, "ofi"] = np.nan
    return out


def add_trades(frame, recv, buy, size, price, bid, ask):
    """Attach signed volume. Count observed trades beyond the pre-trade touch separately."""
    if (np.diff(recv) < 0).any() or (size <= 0).any() or (price <= 0).any():
        raise ValueError("Invalid trades")
    excess = np.where(buy, price - ask, bid - price)
    if (excess < 0).any():
        raise ValueError("Unexpected trade side or quote convention")
    signed = np.where(buy, size, -size)
    volume = np.r_[0, signed.cumsum()]
    t = frame.index.to_numpy() * NS
    frame["signed_volume"] = volume[recv.searchsorted(t)] - volume[recv.searchsorted(t - NS)]
    return {
        "classified_prints": len(recv),
        "contracts": int(size.sum()),
        "prints_beyond_touch": int((excess > 0).sum()),
        "contracts_beyond_touch": int(size[excess > 0].sum()),
        "volume_weighted_excess_ticks": float(np.average(excess, weights=size)),
    }


def ticks(prices):
    if (prices <= 0).any() or (prices % TICK != 0).any():
        raise ValueError("Invalid ES grid")
    return prices // TICK


def book(path):
    check_file(path, BOOK_SHA)
    raw = pd.read_csv(path, usecols=COLUMNS + ["side", "size", "ts_event"], compression="zstd")
    qt, bid, ask, tt, price = streams(raw)
    es = raw[(raw.symbol == "ESZ5") & ((raw["flags"] & SNAPSHOT) == 0)]
    q, tr = es[(es["flags"] & LAST) != 0], es[es.action == "T"]
    if not tr.side.isin(["A", "B"]).all() or (es.ts_event > es.ts_recv).any():
        raise ValueError("Unexpected side or clock")
    frame = seconds(qt, bid, ask, q.bid_sz_00, q.ask_sz_00)
    stats = add_trades(
        frame,
        tt,
        tr.side.to_numpy() == "B",
        tr["size"].to_numpy(),
        price,
        ticks(tr.bid_px_00.to_numpy()),
        ticks(tr.ask_px_00.to_numpy()),
    )
    return frame, {"sample": "ESZ5 MBP-10", "completed_events": len(q), **stats}


def tbbo(path):
    import zstandard

    check_file(path, TBBO_SHA)
    with zstandard.open(path) as stream:
        raw = stream.read()
    start = 8 + int.from_bytes(raw[4:8], "little")
    if raw[:4] != b"DBN\x01" or raw[8:17] != b"GLBX.MDP3" or b"ES.n.0\0" not in raw[:start]:
        raise ValueError("Unexpected DBN metadata")
    rows = np.frombuffer(raw, offset=start, dtype=TBBO)
    expected = {
        "length": 20,
        "rtype": 1,
        "publisher": 1,
        "instrument": 314863,
        "action": b"T",
        "flags": 0,
        "depth": 0,
    }
    if any((rows[k] != v).any() for k, v in expected.items()) or (
        (rows["event"] > rows["recv"]).any() or (np.diff(rows["recv"]) < 0).any()
    ):
        raise ValueError("Unexpected TBBO identity, schema or clock")
    # In this file every unknown-side print has a crossed BBO and vice versa.
    unknown = rows["side"] == b"N"
    if (
        not np.array_equal(unknown, rows["bid"] >= rows["ask"])
        or not (unknown | (rows["side"] == b"A") | (rows["side"] == b"B")).all()
    ):
        raise ValueError("Unexpected TBBO side or spread")
    excluded = rows["recv"][unknown] // NS + 1
    valid = rows[~unknown]
    recv = valid["recv"]
    bid, ask = ticks(valid["bid"]), ticks(valid["ask"])
    frame = seconds(recv, bid, ask, valid["nb"], valid["na"], updates=False, excluded=excluded)
    stats = add_trades(
        frame,
        recv,
        valid["side"] == b"B",
        valid["size"].astype(np.int64),
        ticks(valid["price"]),
        bid,
        ask,
    )
    return frame, {
        "sample": "ES.n.0 TBBO",
        "unknown_crossed": int(unknown.sum()),
        "excluded_seconds": len(np.unique(excluded)),
        **stats,
    }


def capture(stream):
    """Use only MES BBO changes for flow. ES Last does not provide the aggressor side."""
    epoch = datetime(1970, 1, 1)
    checked, copy = tee(csv.reader(stream))
    next(copy, None)
    quotes = []
    excluded = set()
    trades = 0
    for (recv, wire, symbol, prices), row in zip(observations(checked), copy, strict=True):
        if symbol == "ES":
            trades += 1
            continue
        stamp = recv - epoch
        ns = (stamp.days * 86400 + stamp.seconds) * NS + stamp.microseconds * 1000
        t = ns // NS + 1
        if not 0 <= t - (wire - epoch).total_seconds() <= 3:
            excluded.add(t)
        quotes.append((ns, *prices, positive(row[7]), positive(row[8])))
    if not trades or not quotes:
        raise ValueError("Expected both ES Last and MES quotes")
    frame = seconds(*zip(*quotes), excluded=excluded)
    return frame, {
        "sample": "MES recorder",
        "mes_quotes": len(quotes),
        "es_prints": trades,
        "excluded_seconds": len(excluded),
    }


def summary(frame, lag=1):
    """Separate observed features from retrospective, complete-window quote comparisons."""
    t = frame.index.to_series()
    past = t.diff() == 1
    complete = past & (t.shift(-lag - 1) - t == lag + 1)
    mid = (frame.ask + frame.bid) / 2
    spread = frame.ask - frame.bid
    rows = {
        "lag_seconds": lag,
        "observed_seconds": len(frame),
        "consecutive_pairs": int(past.sum()),
        "complete_windows": int(complete.sum()),
        "mean_spread_ticks": float(spread.mean()) if len(frame) else None,
        "median_receipt_age_ms": float(frame.age_ms.median()) if len(frame) else None,
    }
    for field in ("queue", "signed_volume", "ofi"):
        if field not in frame:
            continue
        direction = np.sign(frame[field])
        active = past & direction.notna() & (direction != 0)
        keep = complete & active
        stats = {"active": int(active.sum()), "compared": int(keep.sum())}
        rows[field] = stats
        if not keep.any():
            continue
        sign = direction[keep]
        same = sign * mid.diff()[keep]
        next_move = sign * mid.diff().shift(-1)[keep]
        delayed = sign * mid.diff().shift(-lag - 1)[keep]
        # Signed ask change for positive signals, negative bid change for negative ones.
        delay = sign * (mid.shift(-lag) - mid)[keep] + (spread.shift(-lag) - spread)[keep] / 2
        crossing = (spread.shift(-lag) + spread.shift(-lag - 1))[keep] / 2
        stats.update(
            positive=int((sign > 0).sum()),
            same_second_ticks=float(same.mean()),
            next_second_ticks=float(next_move.mean()),
            delay_touch_ticks=float(delay.mean()),
            delay_touch_p95_ticks=float(delay.quantile(0.95, interpolation="higher")),
            delayed_second_ticks=float(delayed.mean()),
            delayed_favorable=int((delayed > 0).sum()),
            delayed_flat=int((delayed == 0).sum()),
            two_half_spreads_ticks=float(crossing.mean()),
            delayed_less_spreads_ticks=float((delayed - crossing).mean()),
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--book", type=Path, help="Pinned ESZ5 MBP-10 CSV.zst")
    source.add_argument("--tbbo", type=Path, help="Pinned December 2023 ES TBBO DBN.zst")
    source.add_argument("--capture", type=Path, help="One private, offline M4 recorder CSV")
    args = parser.parse_args()
    if args.capture:
        with args.capture.open(encoding="ascii", newline="") as stream:
            frame, meta = capture(stream)
    else:
        frame, meta = book(args.book) if args.book else tbbo(args.tbbo)
    result = {**meta, "all": summary(frame), "six_seconds": summary(frame, lag=6)}
    if args.tbbo:
        et = pd.to_datetime(frame.index, unit="s", utc=True).tz_convert("America/New_York")
        # Exclude the 09:30 boundary itself. It samples the pre-open second.
        day = (et - et.normalize()).total_seconds()
        result["cash_hours"] = summary(frame[(day > 34200) & (day <= 57600)])
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
