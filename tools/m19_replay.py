"""Offline V19 research only. Run with synthetic inputs or local m4_capture CSVs."""

import argparse
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from quant.m4_quotes import HEADER


def fixture(day="2026-01-15", direction=1, *, confirm=True, break_at=None):
    """Invent trade and BBO packets in the recorder format, never market observations."""
    import numpy as np

    if direction not in (-1, 1):
        raise ValueError("Choose a direction")
    pivot = [
        (0, 0),
        (1300, 0),
        (1340, 28),
        (1390, 6),
        (1440, 27),
        (1460, 18),
        (1465, 17),
        (1470, 22),
        (1490, 29),
        (1530, 3),
        (1600, 0),
    ]
    x = np.rint(np.interp(np.arange(2201), *zip(*pivot, strict=True))).astype(int)
    for i in range(len(x)):
        if i < 1300 or i >= 1600:
            x[i] = min(i % 8, 8 - (i % 8))
    start = datetime.fromisoformat(day).replace(tzinfo=UTC, hour=15)
    buf = io.StringIO()
    buf.write(HEADER + "\n")
    for i, move in enumerate(x):
        stamp = start + timedelta(seconds=i)
        price = 24000 + direction * int(move)
        liquidation = price - (0 if confirm else direction)
        bid = liquidation - int(direction == -1)
        timestamp = f"{stamp:%Y-%m-%dT%H:%M:%S}.125000Z,{stamp:%Y-%m-%dT%H:%M:%SZ}"
        buf.write(f"{timestamp},ES,20260320,101,,,,,{price / 4:.2f},{i % 7 + 1}\n")
        if i != break_at:
            buf.write(f"{timestamp},MES,20260320,102,{bid / 4:.2f},{(bid + 1) / 4:.2f},4,3,,\n")
    buf.seek(0)
    return buf


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--fixture", action="store_true", help="No connections. Two invented sessions."
    )
    src.add_argument(
        "--capture",
        nargs="+",
        type=Path,
        help="Local ES Last plus MES BidAsk CSVs, distinct dates.",
    )
    parser.add_argument("--out", type=Path, help="New JSON file for machine-readable evidence.")
    args = parser.parse_args(argv)
    from quant.m19 import study
    from quant.m19_stream import load

    if args.fixture:
        sessions = load(fixture())
        sessions.update(load(fixture("2026-01-16", -1, confirm=False)))
        files = []
    else:
        sessions = {}
        files = []
        for name in args.capture:
            with name.open("rb") as f:
                before = hashlib.file_digest(f, "sha256").hexdigest()
            with name.open("r", encoding="ascii", newline="") as f:
                days = load(f)
            with name.open("rb") as f:
                if before != hashlib.file_digest(f, "sha256").hexdigest():
                    raise ValueError("Recording changed during replay")
            if not days:
                raise ValueError("No completed session seconds in one capture")
            if days.keys() & sessions.keys():
                raise ValueError("Duplicate session across files. Supply one capture per date.")
            files.append(before)
            sessions.update(days)
    result = study(sessions, synthetic=args.fixture)
    result["source_sha256"] = files
    blob = json.dumps(result, allow_nan=False, indent=2) + "\n"
    if args.out:
        with args.out.open("x", encoding="utf8") as f:
            f.write(blob)
        print(result["evidence"], "written to", args.out)
    else:
        print(blob, end="")


if __name__ == "__main__":
    main()
