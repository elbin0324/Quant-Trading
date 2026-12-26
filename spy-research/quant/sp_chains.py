"""Extract daily, standard SPY contracts with 0–45 calendar days left from Shanker v3."""

import argparse
import csv
import gzip
import json
import re
import shutil
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HEADER = b"date,expiry,right,strike,open_interest,iv,gamma\n"
FIELDS = ("open_interest", "implied_volatility", "gamma")
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
STRIKE = re.compile(r"([0-9]{1,5})(?:\.([0-9]{1,3}))?")
YEARS = range(2014, 2026)


def _batches(stream, year):
    import ijson

    # v1 (2019–24) used arrays of arrays. The v3 backfills use a date-keyed object.
    if 2019 <= year <= 2024:
        for records in ijson.items(stream, "item"):
            yield records[0]["date"] if records else None, records
    else:
        yield from ijson.kvitems(stream, "")


def _field(row, key, counts):
    value = row.get(key)
    if value is None or value == "":
        counts[f"missing_{key}"] += 1
        return ""
    text = str(value)
    if not NUMBER.fullmatch(text) or (key == "open_interest" and "." in text):
        counts[f"invalid_{key}"] += 1
        return ""
    return text


def _inverted_calls(records):
    # The 2019-02-14 book has no positive call delta, even for deep ITM contracts.
    negative = False
    for row in records:
        if row["type"].lower() != "call" or row.get("delta") in (None, ""):
            continue
        delta = float(row["delta"])
        if delta > 0:
            return False
        negative |= delta < 0
    return negative


def _day(records, stamp, counts):
    observation = date.fromisoformat(stamp)
    if observation.isoformat() != stamp:
        raise ValueError(f"invalid date {stamp}")
    seen = {}
    counts["read"] += len(records)
    inverted = _inverted_calls(records)
    for row in records:
        if row["date"] != stamp:
            raise ValueError(f"mixed observation dates in {stamp}")
        expiry = row["expiration"]
        end = date.fromisoformat(expiry)
        if end.isoformat() != expiry:
            raise ValueError(f"invalid expiry {expiry}")
        if not 0 <= (end - observation).days <= 45:
            counts["outside_dte"] += 1
            continue
        if inverted:
            counts["inverted_call_deltas"] += 1
            continue
        right = {"call": "C", "put": "P"}.get(row["type"].lower())
        strike = str(row["strike"])
        match = STRIKE.fullmatch(strike)
        if row["symbol"] != "SPY" or not (right and match):
            counts["nonstandard"] += 1
            continue
        code = match[1].zfill(5) + (match[2] or "").ljust(3, "0")
        contract = "SPY" + expiry[2:].replace("-", "") + right + code
        if row["contractID"] != contract or code == "00000000":
            counts["nonstandard"] += 1
            continue
        if contract in seen:
            if row != seen[contract]:
                raise ValueError(f"conflicting duplicate {stamp} {contract}")
            counts["exact_duplicates"] += 1
            continue
        seen[contract] = row
        counts["written"] += 1
        yield stamp, expiry, right, strike, *(_field(row, k, counts) for k in FIELDS)


def _year(job):
    archive, year, target = job
    counts = Counter()
    previous = ""
    with (
        ZipFile(archive) as source,
        source.open(f"spy_options_data_{year % 100:02}.json") as stream,
        target.open("w", encoding="ascii", newline="") as out,
    ):
        writer = csv.writer(out, lineterminator="\n")
        for stamp, records in _batches(stream, year):
            if not records:
                counts["empty"] += 1
                continue
            if stamp <= previous or not stamp.startswith(f"{year}-"):
                raise ValueError(f"unexpected date {stamp} after {previous} in {year}")
            previous = stamp
            counts["days"] += 1
            before = counts["written"]
            writer.writerows(_day(records, stamp, counts))
            if counts["written"] > before:
                counts["days_written"] += 1
    if not counts["written"]:
        raise ValueError(f"no eligible SPY options in {year}")
    return counts


def extract(archive: Path, output: Path, years=YEARS) -> dict:
    """Bound memory to daily batches. Publish the gzip only after all years validate."""
    years = list(years)
    if not years or years != sorted(set(years)) or not set(years) <= set(YEARS):
        raise ValueError("expected increasing years in 2014–2025")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        jobs = [(archive, year, Path(tmp) / f"{year}.csv") for year in years]
        stats = {}
        combined = Path(tmp) / "all.gz"
        with (
            ProcessPoolExecutor(max_workers=min(len(years), 3)) as pool,
            combined.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=2, mtime=0) as out,
        ):
            out.write(HEADER)
            for (_, year, part), counts in zip(jobs, pool.map(_year, jobs), strict=True):
                stats[year] = counts
                with part.open("rb") as stream:
                    shutil.copyfileobj(stream, out)
        combined.replace(output)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(extract(args.archive, args.output), sort_keys=True, indent=2))
