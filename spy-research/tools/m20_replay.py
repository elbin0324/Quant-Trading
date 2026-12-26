"""Offline V20 receipt audit. No broker or data provider connections."""

import argparse
import hashlib
import io
import json
from contextlib import ExitStack
from pathlib import Path

from quant.m20 import run
from tools.m19_replay import fixture


def hidden_stop():
    """One extra invented quote inside a second, before the original last observation."""
    stream = fixture().getvalue()
    marker = "2026-01-15T15:24:38."
    position = stream.index(marker)
    quote = marker + "050000Z,2026-01-15T15:24:38Z,MES,20260320,102,6003.75,6004.00,4,3,,\n"
    return io.StringIO(stream[:position] + quote + stream[position:])


def example():
    """Two partial sessions and an intentionally absent date, with a transient stop."""
    return run(
        [hidden_stop(), fixture("2026-01-16", -1, confirm=False)],
        "2026-01-14",
        "2026-01-16",
        synthetic=True,
    )


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    src = cli.add_mutually_exclusive_group(required=True)
    src.add_argument("--fixture", action="store_true", help="Run the built-in artificial example.")
    src.add_argument("--capture", type=Path, nargs="+", help="Local default M4 recorder CSVs.")
    cli.add_argument("--start", help="First scheduled Eastern session date, YYYY-MM-DD")
    cli.add_argument("--end", help="Last scheduled Eastern session date, YYYY-MM-DD")
    cli.add_argument("--out", type=Path, help="Write a new JSON file.")
    args = cli.parse_args(argv)
    if args.fixture:
        if args.start or args.end:
            cli.error("Fixture dates are fixed")
        result = example()
        hashes = []
    else:
        if not (args.start and args.end):
            cli.error("Declare both --start and --end before reviewing recordings")
        hashes = [digest(path) for path in args.capture]
        with ExitStack() as stack:
            sources = [
                stack.enter_context(p.open(encoding="ascii", newline="")) for p in args.capture
            ]
            result = run(sources, args.start, args.end)
        if hashes != [digest(path) for path in args.capture]:
            raise ValueError("Recording changed during replay")
    result["source_sha256"] = hashes
    blob = json.dumps(result, allow_nan=False, indent=2) + "\n"
    if args.out:
        with args.out.open("x", encoding="utf8") as f:
            f.write(blob)
        print(result["evidence"], "written to", args.out)
    else:
        print(blob, end="")


if __name__ == "__main__":
    main()
