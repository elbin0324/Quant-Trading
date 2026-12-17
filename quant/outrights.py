"""Select one MNQ outright per Eastern day from Branden Morris's full one-minute CSV."""

import argparse
import csv
import re
from collections import Counter
from collections.abc import Iterator
from datetime import date, datetime
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TextIO

from .bars import _CLOSE, _EASTERN, _HEADER, _OPEN, _parse

_SOURCE = "timestamp,rtype,publisher_id,instrument_id,open,high,low,close,volume,symbol"
_MINUTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00(?:\.0{1,9})?Z")
_SYMBOL = re.compile(r"MNQ[HMUZ][0-9](?:-MNQ[HMUZ][0-9])?")
_AUDIT = ["date", "symbol", "rth_bars", "previous_date", "previous_volume"]


def _rows(path: Path) -> Iterator[tuple[date, str, list[str]]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        previous = None
        seen: set[str] = set()
        try:
            if next(reader, None) != _SOURCE.split(","):
                raise ValueError(f"expected header {_SOURCE}")
            for fields in reader:
                if len(fields) != 10:
                    raise ValueError("expected ten fields")
                stamp, rtype, publisher, instrument, *ohlcv, symbol = fields
                if not _MINUTE.fullmatch(stamp):
                    raise ValueError("expected a UTC minute ending in Z")
                utc = datetime.fromisoformat(stamp)
                if previous is not None and utc < previous:
                    raise ValueError("timestamps must be nondecreasing")
                if utc != previous:
                    seen.clear()
                    previous = utc
                if (rtype, publisher) != ("33", "1") or not (
                    instrument.isascii() and instrument.isdigit() and int(instrument) > 0
                ):
                    raise ValueError("expected rtype 33, publisher 1 and a positive instrument ID")
                if not _SYMBOL.fullmatch(symbol):
                    raise ValueError(f"unexpected MNQ symbol {symbol!r}")
                if "-" in symbol:
                    continue
                if symbol in seen:
                    raise ValueError(f"duplicate {symbol} minute")
                seen.add(symbol)
                local = utc.astimezone(_EASTERN)
                if local.weekday() < 5 and _OPEN <= local.time() < _CLOSE:
                    row = [local.replace(tzinfo=None).isoformat(" "), *ohlcv]
                    _parse(row)  # Validate every candidate, including the initial volume window.
                    yield local.date(), symbol, row
        except (csv.Error, ValueError, OverflowError) as exc:
            raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc


def _select(source: Path, bars: TextIO, audit: TextIO) -> None:
    output = csv.writer(bars, lineterminator="\n")
    contracts = csv.writer(audit, lineterminator="\n")
    output.writerow(_HEADER)
    contracts.writerow(_AUDIT)
    prior_day = None
    prior: Counter[str] = Counter()
    total = 0
    for day, minutes in groupby(_rows(source), key=itemgetter(0)):
        # Freeze the choice before counting any of today's volume. A missing
        # contract stays missing, even when another has a complete session.
        chosen = min(prior, key=lambda s: (-prior[s], s)) if prior else None
        volumes: Counter[str] = Counter()
        count = 0
        for _, symbol, row in minutes:
            volumes[symbol] += int(row[-1])
            if symbol == chosen:
                output.writerow(row)
                count += 1
        if chosen is not None:
            contracts.writerow([day, chosen, count, prior_day, prior[chosen]])
        prior_day, prior = day, volumes
        total += count
    if total == 0:
        raise ValueError("no bars selected using previous observed session volume")


def extract(source: Path, output: Path) -> None:
    """Write selected minutes and their contract audit after validating the input."""
    sidecar = output.with_suffix(".contracts.csv")
    if source.resolve() in (output.resolve(), sidecar.resolve()):
        raise ValueError("source and output files must be distinct")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        bars_path, audit_path = Path(temp) / "bars", Path(temp) / "audit"
        with (
            bars_path.open("w", encoding="utf-8", newline="") as bars,
            audit_path.open("w", encoding="utf-8", newline="") as audit,
        ):
            _select(source, bars, audit)
        bars_path.replace(output)
        audit_path.replace(sidecar)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, metavar="SOURCE.csv")
    parser.add_argument("output", type=Path, metavar="OUT.csv")
    args = parser.parse_args()
    try:
        extract(args.source, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
