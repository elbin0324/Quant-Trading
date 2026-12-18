"""Check ES snapshot clocks against a short ESZ5 book. See docs/m5-book.md."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

BOOK_SHA = "ae1263ad15ab64a50b40a318c7f75685fe7ff3fb2660fac245b1d3627a39c877"
TAPE_SHA = "573cd9a1bbe58fda5fb3733b715c953df971cab0d1dccd5a0d9d6a7dfff100ea"
SESSION = datetime(2025, 11, 4, 18, tzinfo=ZoneInfo("America/New_York"))
NS = 1_000_000_000
TICK = 250_000_000
SNAPSHOT, LAST = 32, 128
COLUMNS = (
    "ts_recv rtype publisher_id instrument_id action price flags "
    "bid_px_00 ask_px_00 bid_sz_00 ask_sz_00 symbol"
).split()


def check_file(path, expected):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected revision of {path}")


def streams(frame):
    """Keep completed book events and trades on their own receive clocks."""
    es = frame[(frame.symbol == "ESZ5") & ((frame["flags"] & SNAPSHOT) == 0)]
    if not (
        es.ts_recv.is_monotonic_increasing
        and (es.rtype == 10).all()
        and (es.publisher_id == 1).all()
        and (es.instrument_id == 294973).all()
    ):
        raise ValueError("Unexpected ESZ5 instrument, schema or receive sequence")
    quotes = es[(es["flags"] & LAST) != 0]
    trades = es[es.action == "T"]
    prices = [
        quotes.bid_px_00.to_numpy(),
        quotes.ask_px_00.to_numpy(),
        trades.price.to_numpy(),
    ]
    if (
        quotes.empty
        or trades.empty
        or any((p <= 0).any() or (p % TICK != 0).any() for p in prices)
        or (prices[0] >= prices[1]).any()
        or (quotes[["bid_sz_00", "ask_sz_00"]] <= 0).any().any()
    ):
        raise ValueError("Missing or invalid book or trades")
    bid, ask, trade = (p // TICK for p in prices)
    return quotes.ts_recv.to_numpy(), bid, ask, trades.ts_recv.to_numpy(), trade


def prior(times, clocks):
    """Last record strictly before each comparison, with an open 4 s age limit."""
    idx = np.searchsorted(times, clocks, side="left") - 1
    valid = (idx >= 0) & (clocks - times[idx] < 4 * NS)
    return idx, valid


def audit(tape, frame):
    qt, bid, ask, tt, trade = streams(frame)
    seconds, es = tape[:, :2].T
    if not (
        np.isfinite(tape[:, :2]).all()
        and (np.diff(seconds) > 0).all()
        and (seconds % 1 == 0).all()
        and (es > 0).all()
        and (es * 4 % 1 == 0).all()
    ):
        raise ValueError("Invalid snapshot prices or clock")
    ns = (int(SESSION.timestamp()) + seconds.astype(np.int64)) * NS
    overlap = (ns > qt[0]) & (ns <= qt[-1])
    if not overlap.any():
        raise ValueError("No overlapping TOS snapshots")
    ns = ns[overlap]
    price = (es[overlap] * 4).astype(np.int64)

    # Shift the comparison time only. Never move a capture earlier in the model tape.
    offsets = np.arange(-3, 4)
    clocks = ns + offsets[:, None] * NS
    inside = (clocks > qt[0]) & (clocks <= qt[-1])
    q, quoted = prior(qt, clocks)
    t, printed = prior(tt, clocks)
    quoted &= inside
    printed &= inside
    within = (bid[q] <= price) & (price <= ask[q])
    exact = trade[t] == price
    common = (quoted & printed).all(axis=0)
    rows = []
    for i, offset in enumerate(offsets):
        rows.append(
            {
                "offset_s": int(offset),
                "quotes": int(quoted[i].sum()),
                "inside": int((quoted[i] & within[i]).sum()),
                "trades": int(printed[i].sum()),
                "equal": int((printed[i] & exact[i]).sum()),
                "common_inside": int((common & within[i]).sum()),
                "common_equal": int((common & exact[i]).sum()),
            }
        )
    capture = offsets.tolist().index(0)
    zero = q[capture, quoted[capture]]
    ticks, counts = np.unique(ask[zero] - bid[zero], return_counts=True)
    return {
        "contract": "ESZ5",
        "completed_quotes": len(qt),
        "trade_prints": len(tt),
        "snapshots": len(ns),
        "common_snapshots": int(common.sum()),
        "spread_ticks_at_capture": {str(k): int(n) for k, n in zip(ticks, counts, strict=True)},
        "comparison": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("book", type=Path, help="Pinned November 5 MBP-10 .csv.zst")
    parser.add_argument("--tape", type=Path, default=Path("data/m2/2025-11-05.npy"))
    args = parser.parse_args()
    check_file(args.book, BOOK_SHA)
    check_file(args.tape, TAPE_SHA)
    tape = np.load(args.tape, allow_pickle=False)
    frame = pd.read_csv(args.book, compression="zstd", usecols=COLUMNS)
    print(json.dumps(audit(tape, frame), indent=2))


if __name__ == "__main__":
    main()
