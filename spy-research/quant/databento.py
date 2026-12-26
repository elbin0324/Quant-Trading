"""Convert a local Databento MBP-1 CSV for a single dated MNQ future."""

import argparse
import csv
import re
from collections.abc import Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile

from .quotes import HEADER, Quote, format_quote, parse_quote

_BOOK = ("bid_px_00", "ask_px_00", "bid_sz_00", "ask_sz_00")
_STAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.([0-9]{1,9}))?(?:Z|\+00:00)"
)
_BAD_TS_RECV = 1 << 3
_MAYBE_BAD_BOOK = 1 << 2
_UNDEF_SIZE = (1 << 32) - 1


def _quote(row: dict[str, str]) -> tuple[str, Quote]:
    match = _STAMP.fullmatch(row["ts_recv"])
    if not match:
        raise ValueError("expected an ISO UTC ts_recv with up to nine fractional digits")
    # Fixed-width UTC keys retain nanosecond ordering even within a microsecond.
    stamp = match[1] + "." + (match[2] or "").ljust(9, "0")
    if row.get("rtype", "1") != "1" or row.get("publisher_id", "1") != "1":
        raise ValueError("expected GLBX.MDP3 MBP-1 records")
    flags = row.get("flags", "0")
    if not re.fullmatch(r"[0-9]{1,3}", flags) or int(flags) > 255:
        raise ValueError("invalid flags")
    if int(flags) & (_BAD_TS_RECV | _MAYBE_BAD_BOOK) or row.get("action") == "R":
        raise ValueError("unreliable timestamp, book gap or book reset")
    fields = [row[name] for name in _BOOK]
    if any("\r" in value or "\n" in value for value in fields):
        raise ValueError("line break in book field")
    quote = parse_quote(",".join([stamp[:-3] + "Z", *fields]))
    # A valid USD ask must fit in a signed 64-bit DBN price at 1e-9 precision.
    if quote.ask * 250_000_000 >= 1 << 63:
        raise ValueError("expected human-readable prices in index points")
    if max(quote.bid_size, quote.ask_size) >= _UNDEF_SIZE:
        raise ValueError("undefined or out-of-range size")
    return stamp, quote


def _read(path: Path, symbol: str, instrument_id: int | None) -> Iterator[Quote]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        try:
            header = next(rows, [])
            if not header or "" in header or len(set(header)) != len(header):
                raise ValueError("expected a CSV header with unique column names")
            missing = {"ts_recv", *_BOOK} - set(header)
            if missing:
                raise ValueError("missing columns " + ", ".join(sorted(missing)))
            if "symbol" not in header and instrument_id is None:
                raise ValueError("missing symbol column, supply a verified --instrument-id")
            if instrument_id is not None and "instrument_id" not in header:
                raise ValueError("missing instrument_id column")
            previous = None
            for fields in rows:
                if len(fields) != len(header):
                    raise ValueError("wrong number of CSV fields")
                row = dict(zip(header, fields))
                if "symbol" in row and row["symbol"] != symbol:
                    raise ValueError(f"expected raw symbol {symbol} on every row")
                if "instrument_id" in row:
                    raw_id = row["instrument_id"]
                    if not re.fullmatch(r"[1-9][0-9]{0,9}", raw_id) or int(raw_id) >= 1 << 32:
                        raise ValueError("invalid instrument_id")
                    if instrument_id is None:
                        instrument_id = int(raw_id)
                    elif int(raw_id) != instrument_id:
                        raise ValueError("instrument_id mismatch")
                stamp, quote = _quote(row)
                if previous is not None and stamp < previous:
                    raise ValueError("ts_recv must be nondecreasing at nanosecond precision")
                previous = stamp
                yield quote
            if previous is None:
                raise ValueError("expected at least one quote")
        except (csv.Error, ValueError) as exc:
            raise ValueError(f"{path}:{rows.line_num or 1}: {exc}") from exc


def convert(
    source: str | Path, destination: str | Path, *, symbol: str, instrument_id: int | None = None
) -> int:
    """Publish a new replay CSV only after full validation. Return the row count."""
    if not re.fullmatch(r"MNQ[HMUZ][0-9]", symbol):
        raise ValueError("expected a single quarterly CME raw symbol such as MNQZ6")
    dest = Path(destination)
    if dest.exists():
        raise FileExistsError(f"destination already exists: {dest}")
    temp = NamedTemporaryFile("w", encoding="utf-8", newline="", dir=dest.parent, delete=False)
    try:
        with temp:
            temp.write(HEADER + "\n")
            count = 0
            for quote in _read(Path(source), symbol, instrument_id):
                temp.write(format_quote(quote) + "\n")
                count += 1
        # Linking on the same filesystem fails if another process created dest.
        dest.hardlink_to(temp.name)
        return count
    finally:
        Path(temp.name).unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--symbol", required=True, help="CME raw symbol, e.g. MNQZ6")
    parser.add_argument("--instrument-id", type=int, help="independently verified Databento ID")
    args = parser.parse_args()
    try:
        count = convert(**vars(args))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Wrote {count:,} {args.symbol} quotes to {args.destination}")


if __name__ == "__main__":
    main()
