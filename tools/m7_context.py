"""Lagged Cboe risk measures for Model 7. See docs/m7-research.md."""

import argparse
import csv
import hashlib
import io
import math
from bisect import bisect_left
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import urlopen

CACHE = Path("data/m7daily")
SYMBOLS = ("VIX", "SKEW", "VVIX", "VXN", "RVX")
URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{}_History.csv"
NAMES = ("vix", "skew", "vvix", "vxn_ratio", "rvx_ratio")
KEYS = ("m_known", "m_vix", "m_vxn_ratio", "m_rvx_ratio", *(f"m_{n}_z" for n in NAMES))
STUDY_DIGEST = "15720c25292b28c1c62d8f8c0c32da2cf502e81bf1f3b8a935c92df9b63d53ad"


def _closes(symbol, body):
    rows = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
    field = symbol if symbol in ("SKEW", "VVIX") else "CLOSE"
    if not {"DATE", field}.issubset(rows.fieldnames or []):
        raise ValueError(f"Unexpected {symbol} header")
    values = {}
    for row in rows:
        d = datetime.strptime(row["DATE"], "%m/%d/%Y").date()
        v = float(row[field])
        if d in values or not math.isfinite(v) or v <= 0:
            raise ValueError(f"Bad {symbol} close on {d}")
        values[d] = v
    if not values:
        raise ValueError(f"Empty {symbol} history")
    return values


def _z(value, history):
    mean = math.fsum(history) / len(history)
    sd = math.sqrt(math.fsum((x - mean) ** 2 for x in history) / len(history))
    return min(4.0, max(-4.0, (value - mean) / sd)) if sd > 0 else 0.0


def _build(days, sessions, tables):
    # The calendar, not the data or the caller's subset, defines the prior close.
    observations = {}
    for d in sessions:
        if all(d in tables[symbol] for symbol in SYMBOLS):
            vix, skew, vvix, vxn, rvx = (tables[symbol][d] for symbol in SYMBOLS)
            observations[d] = vix, skew, vvix, vxn / vix, rvx / vix
    out = {}
    for day in days:
        i = bisect_left(sessions, date.fromisoformat(day))
        out[day] = dict.fromkeys(KEYS, 0.0)
        if i == 0 or sessions[i - 1] not in observations:
            continue
        prior = observations[sessions[i - 1]]
        dates = sessions[max(0, i - 66) : i - 1]
        past = [observations[d] for d in dates if d in observations][-60:]
        if len(past) < 60:
            continue
        scores = [_z(v, seq) for v, seq in zip(prior, zip(*past, strict=True), strict=True)]
        out[day] = dict(zip(KEYS, (1.0, prior[0], prior[3], prior[4], *scores), strict=True))
    return out


def features(days: Iterable[str], *, folder: Path = CACHE) -> dict[str, dict[str, float]]:
    """Read the offline cache. Every date uses only earlier NYSE sessions."""
    import exchange_calendars as xc

    days = list(days)
    if not days:
        return {}
    start = date.fromisoformat(min(days)) - timedelta(days=120)
    calendar = xc.get_calendar("XNYS", start=start.isoformat(), end=max(days))
    tables = {s: _closes(s, (folder / f"{s}.csv").read_bytes()) for s in SYMBOLS}
    return _build(days, list(calendar.sessions.date), tables)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=CACHE)
    parser.add_argument("--fetch", action="store_true", help="Download missing inputs only")
    parser.add_argument("--verify", action="store_true", help="Check the study's daily features")
    args = parser.parse_args()
    if args.fetch:
        args.folder.mkdir(parents=True, exist_ok=True)
    for s in SYMBOLS:
        path = args.folder / f"{s}.csv"
        if args.fetch and not path.exists():
            with urlopen(URL.format(s), timeout=45) as response:
                body = response.read()
            _closes(s, body)
            with path.open("xb") as f:
                f.write(body)
        body = path.read_bytes()
        values = _closes(s, body)
        print(path.name, len(values), min(values), max(values), hashlib.sha256(body).hexdigest())
    if args.verify:
        from quant.m2_sim import sessions

        # Later appends can change the raw hashes without affecting the study.
        rows = features(sessions(), folder=args.folder)
        digest = hashlib.sha256()
        for day, row in rows.items():
            values = ",".join(f"{row[key]:.10f}" for key in KEYS)
            digest.update(f"{day},{values}\n".encode("ascii"))
        print("Daily features", len(rows), digest.hexdigest())
        if digest.hexdigest() != STUDY_DIGEST:
            raise SystemExit("Daily context differs from the Model 7 study")


if __name__ == "__main__":
    main()
