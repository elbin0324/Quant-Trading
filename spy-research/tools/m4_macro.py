"""Rebuild lagged Cboe closes and scheduled US event clocks. See docs/m4-data.md."""

import argparse
import csv
import hashlib
import math
import re
import xml.etree.ElementTree as ET
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

START, END = date(2020, 1, 1), date(2026, 12, 11)
YEARS = range(START.year, END.year + 1)
TENORS = ("vix", "vix9d", "vix3m")
BLS = {
    "Consumer Price Index": "CPI",
    "Employment Situation": "EMPLOYMENT",
    "Producer Price Index": "PPI",
    "Job Openings and Labor Turnover Survey": "JOLTS",
}
URLS = {
    **{f"{y}bls.html": f"https://www.bls.gov/schedule/{y}/home.htm" for y in YEARS},
    **{
        f"{v}.csv": f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{v.upper()}_History.csv"
        for v in TENORS
    },
    "USMPD.xlsx": "https://www.frbsf.org/wp-content/uploads/USMPD.xlsx",
}


def closes(path):
    values = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            d = datetime.strptime(row["DATE"], "%m/%d/%Y").date()
            if START - timedelta(days=4) <= d < END:
                value = float(row["CLOSE"])
                if d in values or not (math.isfinite(value) and value > 0):
                    raise ValueError(f"Bad close in {path} on {d}")
                values[d] = value
    return values


def lagged(tables, start=START, end=END):
    days = sorted(set.intersection(*(set(table) for table in tables)))
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        j = bisect_left(days, d)
        if j == 0 or (d - days[j - 1]).days > 4:
            raise ValueError(f"Missing prior common Cboe date for {d}")
        prior = days[j - 1]
        v, short, long = (t[prior] for t in tables)
        yield d, prior, v, short, long, round(short / v, 8), round(v / long, 8)


def bls(text):
    # Match adjacent cells in one release row, never a different event's time.
    rows = re.findall(
        r'class="date-cell"><p>([^<]+)</p></td>\s*'
        r'<td class="time-cell"><p>([^<]+)</p></td>\s*'
        r'<td class="desc-cell"><p><strong>([^<]+)</strong>',
        text,
    )
    for day, clock, name in rows:
        if name in BLS:
            stamp = datetime.strptime(day + " " + clock, "%A, %B %d, %Y %I:%M %p")
            yield stamp.date(), (6 + stamp.hour) * 3600 + 60 * stamp.minute, BLS[name]


def fed(path):
    # USMPD uses Excel's 1900 date system and Eastern local times.
    meetings = set()
    with ZipFile(path) as book:
        names = ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        for number, title, label, expected in (
            (2, "Statements", "FOMC", 72000),
            (3, "Press Conferences", "FOMC_PRESS", 73800),
            (5, "Minutes", "FOMC_MINUTES", 72000),
        ):
            if names[number - 1].get("name") != title:
                raise ValueError(f"Expected USMPD sheet {title}")
            sheet = ET.fromstring(book.read(f"xl/worksheets/sheet{number}.xml"))
            header, *rows = sheet.findall(".//{*}row")
            columns = {"A": "Date", "B": "date_time"}
            if label == "FOMC":
                columns["D"] = "Unscheduled"
            for row in [header, *rows]:
                cells = {c.get("r").rstrip("0123456789"): c for c in row}
                data = {key: "".join(cells[key].itertext()) for key in columns}
                if row is header:
                    if data != columns:
                        raise ValueError(f"Unexpected USMPD columns in {title}")
                    continue
                stamp = datetime(1899, 12, 30) + timedelta(seconds=round(float(data["B"]) * 86400))
                day = stamp.date()
                if not START <= day <= END:
                    continue
                if label == "FOMC":
                    if data["D"] == "1":
                        continue
                    if data["D"] != "0":
                        raise ValueError(f"Unclear meeting status on {day}")
                    meetings.add(day)
                if label == "FOMC_PRESS" and day not in meetings:
                    continue
                s = (stamp.hour + 6) * 3600 + stamp.minute * 60 + stamp.second
                if s != expected or int(data["A"]) != int(float(data["B"])):
                    raise ValueError(f"Unexpected {title} timestamp {stamp}")
                yield day, s, label


def write(path, header, rows):
    with path.open("x", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(header.split(","))
        out.writerows(rows)
    print(path, len(rows), hashlib.sha256(path.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Private source cache")
    parser.add_argument("--fetch", action="store_true", help="Download missing inputs")
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()
    if args.fetch:
        args.folder.mkdir(parents=True, exist_ok=True)
        for name, url in URLS.items():
            path = args.folder / name
            if not path.exists():
                with urlopen(url, timeout=45) as response:
                    body = response.read()
                path.write_bytes(body)
    macro = list(lagged([closes(args.folder / f"{v}.csv") for v in TENORS]))
    news = list(fed(args.folder / "USMPD.xlsx"))
    for year in YEARS:
        events = list(bls((args.folder / f"{year}bls.html").read_text(encoding="utf-8")))
        counts = Counter(n for d, _, n in events if d.year == year)
        if any(not 10 <= counts[key] <= 13 for key in BLS.values()):
            raise ValueError(f"Check BLS schedule for {year}: {counts}")
        news.extend(row for row in events if START <= row[0] <= END)
    counts = Counter(n for _, _, n in news)
    if (
        len(news) != len(set(news))
        or any(d.weekday() >= 5 for d, _, _ in news)
        or [counts[n] for n in ("FOMC", "FOMC_PRESS", "FOMC_MINUTES")] != [55, 55, 56]
    ):
        raise ValueError(f"Check event coverage: {counts}")
    print(counts)
    args.out.mkdir(parents=True, exist_ok=True)
    write(args.out / "m4macro.csv", "date,asof,vix,vix9d,vix3m,short_ratio,term_ratio", macro)
    write(args.out / "m4news.csv", "date,s,name", sorted(news))


if __name__ == "__main__":
    main()
