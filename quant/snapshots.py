"""Extract second-resolution /NQ, /ES or SPY snapshots from the Thinkorswim weekly archive."""

import argparse
import json
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

WEEK = re.compile(r"Zipped data (202[1-5])/TOS Kaggle data week ending \1 [0-9]{2} [0-9]{2}\.csv")
ODD_WEEK = "Zipped data 2024/TOS Kaggle data week ending 2024 09 013csv.csv"
FINAL_WEEK = "Zipped data 2026/TOS Kaggle data week ending 2026 01 02.csv"
PRICE = re.compile(rb"([0-9]{1,8})(?:\.(0+|250*|50*|750*))?")


SPY_PRICE = re.compile(rb"[0-9]+(?:\.[0-9]+)?")
COLUMNS = {"ES": 2, "NQ": 3, "SPY": 5}


def _week(job):
    archive, name, symbol = job
    column = COLUMNS[symbol]
    spy = symbol == "SPY"
    width = 6 if spy else 4
    low, high = (100, 2000) if spy else (4000, 400000)
    pattern = SPY_PRICE if spy else PRICE
    with ZipFile(archive) as source:
        lines = source.read(name).removeprefix(b"\xef\xbb\xbf").splitlines()
    counts = Counter(files=1)
    sep = b"\t" if b"\t" in lines[0] else b","
    header = lines[0].split(sep)
    if header[:4] == [b"ID", b"TimeStamp", b"/ES", b"/NQ"]:
        if spy and header[5:6] != [b"SPY"]:
            raise ValueError(f"expected SPY in column six in {name}")
        lines.pop(0)
    elif header[0].isdigit():
        counts["headerless"] += 1
    else:
        raise ValueError(f"unknown columns in {name}")
    if sep == b"\t":
        counts["tab_files"] += 1
    if lines and int(lines[0].split(sep, 1)[0]) > int(lines[-1].split(sep, 1)[0]):
        lines.reverse()
        counts["reversed_files"] += 1
    counts["rows"] = len(lines)
    result = []
    previous = ""
    last_value = 0
    for line in lines:
        fields = line.split(sep, width)
        if len(fields) < width:
            counts["malformed"] += 1
            continue
        try:
            raw = fields[1].decode("ascii")
            ts = (
                datetime.strptime(raw, "%m/%d/%Y %H:%M:%S")
                if "/" in raw
                else datetime.fromisoformat(raw)
            )
            if ts.tzinfo or ts.microsecond or ("/" not in raw and len(raw) < 19):
                raise ValueError
        except ValueError:
            counts["bad_timestamp"] += 1
            continue
        if not (
            2021 <= ts.year <= 2025
            and ts.weekday() < 5
            and 34200 <= ts.hour * 3600 + ts.minute * 60 + ts.second <= 57600
        ):
            counts["outside"] += 1
            continue
        price = pattern.fullmatch(fields[column])
        if not price:
            counts["invalid_price"] += 1
            continue
        if spy:
            output_price = fields[column].decode("ascii")
            value = Decimal(output_price)
        else:
            value = int(price[1]) * 4 + int(((price[2] or b"") + b"00")[:2]) // 25
            output_price = str(value)
        if value == 0:
            counts["invalid_price"] += 1
            continue
        stamp = ts.isoformat(" ")
        if stamp <= previous:
            counts["duplicate" if stamp == previous else "backwards"] += 1
            continue
        if not low <= value <= high or (
            previous[:10] == stamp[:10] and abs(value - last_value) * 10 > last_value
        ):
            counts["outlier"] += 1
            continue
        result.append(f"{stamp},{output_price}\n")
        previous, last_value = stamp, value
    return counts, result


def extract(archive: Path, output: Path, symbol: str = "NQ") -> Counter:
    if symbol not in COLUMNS:
        raise ValueError("expected symbol ES, NQ or SPY")
    with ZipFile(archive) as source:
        names = [n for n in source.namelist() if WEEK.fullmatch(n) or n in (ODD_WEEK, FINAL_WEEK)]
        names.sort(key=lambda name: name.replace("013csv.csv", "13.csv"))
    counts = Counter()
    previous = ""
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        ProcessPoolExecutor(max_workers=4) as pool,
        output.open("w", encoding="ascii", newline="") as stream,
    ):
        field = "spy_price" if symbol == "SPY" else f"{symbol.lower()}_ticks"
        stream.write(f"timestamp,{field}\n")
        for stats, rows in pool.map(_week, [(archive, n, symbol) for n in names]):
            counts.update(stats)
            for row in rows:
                stamp = row[:19]
                if stamp <= previous:
                    counts["duplicate" if stamp == previous else "backwards"] += 1
                    continue
                if previous[:10] != stamp[:10]:
                    counts["days"] += 1
                previous = stamp
                stream.write(row)
                counts["written"] += 1
    if not previous:
        raise ValueError(f"no eligible {symbol} snapshots found")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--symbol", choices=COLUMNS, default="NQ")
    args = parser.parse_args()
    print(json.dumps(extract(args.archive, args.output, args.symbol), sort_keys=True))
