"""Convert the Marilux SPY November 2026 research sample to daily chain CSV."""

import argparse
import csv
import gzip
import json
from collections import Counter
from io import TextIOWrapper
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .sp_chains import HEADER, _day

MEMBER = "SPY_options_eod_2026-11.csv"
REQUIRED = {
    "date",
    "contract",
    "expiration",
    "type",
    "strike",
    "open_interest",
    "iv",
    "delta",
    "gamma",
    "volume",
}


def _record(row):
    if None in row or None in row.values() or row["type"] not in ("C", "P"):
        raise ValueError("malformed Marilux row")
    # The shared validator rebuilds the full SPY ID, including the root and strike.
    row["symbol"] = "SPY"
    row["contractID"] = row.pop("contract")
    row["implied_volatility"] = row.pop("iv")
    row["type"] = "call" if row["type"] == "C" else "put"
    return row


def _convert(source, out):
    rows = csv.DictReader(source)
    names = rows.fieldnames or []
    if not REQUIRED.issubset(names) or len(names) != len(set(names)):
        raise ValueError("missing or duplicate Marilux fields")
    out.write(HEADER.decode("ascii"))
    writer = csv.writer(out, lineterminator="\n")
    counts = Counter()
    previous = {}
    last = ""
    for stamp, batch in groupby(rows, itemgetter("date")):
        if not stamp.startswith("2026-11-") or stamp <= last:
            raise ValueError(f"unexpected date {stamp} after {last}")
        last = stamp
        records = [_record(row) for row in batch]
        contracts = {
            (row["expiration"], row["type"][0].upper(), row["strike"]): row for row in records
        }
        current = {}
        before = counts["written"]
        for result in _day(records, stamp, counts):
            writer.writerow(result)
            _, expiry, right, strike, oi, iv, gamma = result
            if not iv and stamp == expiry:
                counts["expiry_missing_iv"] += 1
            if gamma and float(gamma) == 0:
                counts["zero_gamma"] += 1
            if not oi:
                continue
            if int(oi) == 0:
                counts["zero_open_interest"] += 1
            record = contracts[(expiry, right, strike)]
            key = record["contractID"]
            volume = int(record["volume"] or 0)
            current[key] = int(oi), volume
            if key in previous:
                prior, prior_volume = previous[key]
                change = abs(int(oi) - prior)
                counts["matched"] += 1
                counts["changed"] += change > 0
                counts["above_prior_volume"] += change > prior_volume
                counts["above_current_volume"] += change > volume
        if before == counts["written"]:
            raise ValueError(f"no eligible contracts on {stamp}")
        previous = current
        counts["days"] += 1
    if not counts["days"]:
        raise ValueError("empty Marilux sample")
    return counts


def extract(archive: Path, output: Path) -> Counter:
    """Keep the dated observation intact. Never substitute zero for missing OI or IV."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        target = Path(folder) / "chains.gz"
        with (
            ZipFile(archive) as source,
            source.open(MEMBER) as raw,
            TextIOWrapper(raw, encoding="ascii", newline="") as rows,
            target.open("wb") as dest,
            gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0) as compressed,
            TextIOWrapper(compressed, encoding="ascii", newline="") as out,
        ):
            counts = _convert(rows, out)
        target.replace(output)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(extract(args.archive, args.output), indent=2, sort_keys=True))
