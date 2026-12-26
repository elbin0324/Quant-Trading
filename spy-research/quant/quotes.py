"""Streaming MNQ top-of-book quotes. CSV prices are points, in-memory prices ticks."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

HEADER = "timestamp,bid,ask,bid_size,ask_size"
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
_PRICE = re.compile(r"([0-9]+)(?:\.(0+|250*|50*|750*))?")


@dataclass(frozen=True, slots=True)
class Quote:
    """An MNQ quote at a UTC instant. One tick is 0.25 index points."""

    ts: datetime
    bid: int
    ask: int
    bid_size: int
    ask_size: int

    def __post_init__(self) -> None:
        if not isinstance(self.ts, datetime) or self.ts.utcoffset() is None:
            raise ValueError("timestamp requires a UTC offset")
        try:
            object.__setattr__(self, "ts", self.ts.astimezone(UTC))
        except OverflowError as exc:
            raise ValueError("timestamp outside UTC datetime range") from exc
        if type(self.bid) is not int or type(self.ask) is not int or self.bid <= 0 or self.ask <= 0:
            raise ValueError("bid and ask must be positive integer ticks")
        if self.bid >= self.ask:
            raise ValueError("bid must be strictly below ask")
        if (
            type(self.bid_size) is not int
            or type(self.ask_size) is not int
            or self.bid_size <= 0
            or self.ask_size <= 0
        ):
            raise ValueError("bid_size and ask_size must be positive integers")

    @property
    def mid(self) -> float:
        """Midpoint in ticks, including half ticks."""
        return (self.bid + self.ask) / 2


def _ticks(value: str, field: str) -> int:
    match = _PRICE.fullmatch(value)
    if not match:
        raise ValueError(f"{field} must be a decimal multiple of 0.25")
    # Only the first two fractional digits can be nonzero on the quarter grid.
    cents = int(((match[2] or "") + "00")[:2])
    return int(match[1]) * 4 + cents // 25


def parse_quote(line: str) -> Quote:
    fields = line.removesuffix("\n").removesuffix("\r").split(",")
    if len(fields) != 5:
        raise ValueError(f"expected 5 fields, got {len(fields)}")
    stamp, bid, ask, bid_size, ask_size = fields
    if not _TIMESTAMP.fullmatch(stamp):
        raise ValueError("expected ISO timestamp with UTC offset and at most 6 fractional digits")
    try:
        ts = datetime.fromisoformat(stamp)
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {stamp}") from exc
    if not (
        bid_size.isascii() and bid_size.isdigit() and ask_size.isascii() and ask_size.isdigit()
    ):
        raise ValueError("bid_size and ask_size must be positive integers")
    return Quote(ts, _ticks(bid, "bid"), _ticks(ask, "ask"), int(bid_size), int(ask_size))


def _points(ticks: int) -> str:
    whole, quarters = divmod(ticks, 4)
    return f"{whole}.{quarters * 25:02d}"


def format_quote(q: Quote) -> str:
    stamp = q.ts.isoformat().replace("+00:00", "Z")
    return f"{stamp},{_points(q.bid)},{_points(q.ask)},{q.bid_size},{q.ask_size}"


def read_quotes(path: str | Path) -> Iterator[Quote]:
    """Read a nonempty CSV in timestamp order, preserving ties."""
    with open(path, encoding="utf-8") as source:
        if source.readline().removesuffix("\n") != HEADER:
            raise ValueError(f"{path}:1: expected header {HEADER}")
        previous = None
        for number, line in enumerate(source, 2):
            try:
                quote = parse_quote(line)
                if previous is not None and quote.ts < previous:
                    raise ValueError("timestamps must be nondecreasing")
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
            previous = quote.ts
            yield quote
        if previous is None:
            raise ValueError(f"{path}:2: expected at least one quote")
