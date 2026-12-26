"""Offline audit of the pinned late-2026 intraday option snapshots. No trades or forecasts."""

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

import duckdb

from tools.m7_call_check import CASES, clock, session

ET = ZoneInfo("America/New_York")
DIGESTS = {
    "SPY": "fd0c2ebedbb3540a1362f7a0de564482284acbd4261a97fa97a40d3642cc9b78",
    "SPX": "15283493b2e7a78083f37fac5542ab87e87d889823ba957241f8ab7cc01945c4",
}


def verify(root, symbol, recovered=None):
    """Validate every snapshot, including the date directory, before reading it."""
    digest = hashlib.sha256()
    by_date = defaultdict(list)
    for path in sorted(root.glob(f"*/{symbol}__*.parquet")):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{path.relative_to(root).as_posix()} {sha}\n".encode())
        by_date[date.fromisoformat(path.parent.name)].append(str(path))
    if digest.hexdigest() != DIGESTS[symbol]:
        raise ValueError(f"Missing or different {symbol} files. See docs/m8-gex-research.md")
    if recovered:
        manifest = Path(__file__).with_name("m8_gex_recovered.tsv")
        with manifest.open() as f:
            for row in csv.DictReader(f, delimiter="\t"):
                name = row["local_name"]
                if not name.startswith(symbol + "__"):
                    continue
                path = recovered / name
                if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                    raise ValueError(f"Hash mismatch for {name}")
                day = datetime.strptime(name[5:13], "%Y%m%d").date()
                by_date[day].append(str(path))
    return by_date


def bars(path):
    """Take unadjusted minute high/low only to diagnose the data clock."""
    prices = {}
    with gzip.open(path, "rt") as f:
        for r in csv.DictReader(f):
            key = datetime.fromisoformat(r["timestamp"]).replace(tzinfo=ET)
            if key in prices:
                raise ValueError(f"Duplicate price minute {key}")
            prices[key] = float(r["low"]), float(r["high"])
    return prices


def close(day):
    # The verified sample runs Sep 10 to Dec 17 2026.
    return datetime.combine(day, time(13 if day == date(2026, 11, 27) else 16), ET)


def snapshots(db, files):
    """Group by actual timestamps. Duplicate strike/expiration/right keys are not netted."""
    db.execute(
        """
        create or replace temp table chain as
        select symbol,feed_ts,feed_ts::timestamptz as feed,capture_ts::timestamptz as captured,
               spot,expiry::date as expiry,strike,type,oi,volume,iv,gamma
        from read_parquet(?)
    """,
        [files],
    )
    rows = db.execute("""
        select symbol,contains(feed_ts,'T'),feed,captured,spot,count(*),
               count(*)-count(distinct (expiry,strike,type)),
               count(*) filter(where expiry=captured::date),
               count(*) filter(where expiry-captured::date between 1 and 7),
               count(*) filter(where gamma<0),count(*) filter(where iv<=0)
        from chain group by all order by captured
    """).fetchall()
    if len(rows) != len(files) or len({r[3] for r in rows}) != len(rows):
        raise ValueError("Expected one distinct capture per file")
    return rows


def changes(db, starts, ends, stats):
    """SPY only. Compare identical contracts in immediately adjacent eligible snapshots."""
    n, oi, vol, down = db.execute(
        """
        with snapshots as (
            select captured,lag(captured) over(order by captured) as prev
            from (select distinct captured from chain where captured>=? and captured<?)
        )
        select count(*),count(*) filter(where a.oi<>b.oi),
               count(*) filter(where a.volume>b.volume),
               count(*) filter(where a.volume<b.volume)
        from snapshots s
        join chain a on a.captured=s.captured
        join chain b on b.captured=s.prev and a.expiry=b.expiry
                     and a.strike=b.strike and a.type=b.type
        where a.expiry-a.captured::date between 0 and 7
          and least(a.oi,b.oi,a.volume,b.volume)>=0
          and a.oi+b.oi+a.volume+b.volume is not null
    """,
        [starts, ends],
    ).fetchone()
    stats.update(matched=n, oi_changed=oi, volume_up=vol, volume_down=down)


def estimate(db, row):
    """Reprice a paired call/put proxy within 3% of the snapshot spot."""
    _, _, feed, _, spot, *_ = row
    groups = defaultdict(dict)
    for expiry, strike, kind, oi, iv in db.execute(
        """
        select expiry,strike,type,oi,iv from chain
        where captured=? and abs(strike/spot-1)<=0.03
          and (symbol='SPY' or expiry=captured::date)
          and isfinite(iv) and iv>0 and isfinite(oi) and oi>=0
    """,
        [row[3]],
    ).fetchall():
        left = (close(expiry) - feed).total_seconds() / (365 * 86400)
        if left <= 0:
            continue
        sigma = iv * math.sqrt(left)
        d1 = math.log(spot / strike) / sigma + sigma / 2
        gamma = math.exp(-0.5 * d1**2) / (math.sqrt(2 * math.pi) * spot * sigma)
        if kind in groups[expiry, strike]:
            raise ValueError("Ambiguous contract in post check")
        groups[expiry, strike][kind] = gamma * oi * spot**2
    paired = defaultdict(dict)
    for (expiry, strike), sides in groups.items():
        if sides.keys() == {"C", "P"}:
            paired[str(expiry)][strike] = sides["C"] - sides["P"]
    return paired


def level_check(db, row, previous):
    paired = estimate(db, row)
    same_day = str(row[3].date())
    # Rank each expiration/strike individually, then aggregate expirations by strike.
    cells = {(e, k): v for e, line in paired.items() for k, v in line.items()}
    summed = defaultdict(float)
    for (_, k), v in cells.items():
        summed[k] += v
    ranks = {
        "expiries": len(paired),
        "largest_abs_cell": max(sorted(cells), key=lambda key: abs(cells[key])),
        "largest_abs_summed_strike": max(sorted(summed), key=lambda key: abs(summed[key])),
        "previous_capture": previous[3].astimezone(ET).isoformat() if previous else None,
    }
    if previous:
        prior = estimate(db, previous).get(same_day, {})
        ranks["change_millions_same_day"] = {
            str(k): round((paired[same_day][k] - prior[k]) / 1e6, 2)
            for k in (690, 695, 700, 705, 710, 715)
            if k in paired[same_day] and k in prior
        }
    ranks["selected_expiries"] = {
        exp: {
            "paired": len(gex),
            "top_abs_strike": max(sorted(gex), key=lambda k: abs(gex[k])),
            "net_millions": {
                str(k): round(gex[k] / 1e6, 2) for k in (690, 695, 700, 705, 710, 715) if k in gex
            },
        }
        for exp, gex in sorted(paired.items())
        if exp in (same_day, "2026-12-18") and gex
    }
    return ranks


def es_check(db, rows, day, folder):
    """Only Dec 15. Use a separate, dated futures bar that ended before the index stamp."""
    t = clock(2132907771943063868)
    row = [r for r in rows if max(r[2], r[3]) < t][-1]
    feed = row[2].astimezone(ET)
    es = session(folder, "ESH27.CME", day)[feed.hour * 60 + feed.minute - 1][3]
    basis = es - row[4]
    gex = estimate(db, row)[str(day)]
    nearby = min(sorted(gex), key=lambda k: abs(k + basis - 6967))
    return {
        "feed": feed.isoformat(),
        "captured": row[3].astimezone(ET).isoformat(),
        "spot": row[4],
        "previous_es": es,
        "additive_basis": round(basis, 2),
        "paired_0dte": len(gex),
        "top_abs_strike": max(sorted(gex), key=lambda k: abs(gex[k])),
        "closest_strike_to_6967": nearby,
        "net_millions": round(gex[nearby] / 1e6, 2),
        "abs_rank": 1 + sum(abs(v) > abs(gex[nearby]) for v in gex.values()),
    }


def audit(root, symbol, prices, recovered=None, futures=None):
    files = verify(root, symbol, recovered)
    db = duckdb.connect(config={"threads": 2, "memory_limit": "768MB"})
    db.execute("set TimeZone='UTC'")
    stats = defaultdict(Counter)
    delays = defaultdict(list)
    examples = {}
    for day, paths in sorted(files.items()):
        rows = snapshots(db, paths)
        start = datetime.combine(day, time(9, 30), ET)
        end = close(day)
        eligible = []
        group = "offset" if rows[0][1] else "naive"
        s = stats[group]
        s["dates"] += 1
        for row in rows:
            sym, offset, feed, captured, spot, n, extra, today, dated, neg, no_iv = row
            if sym != symbol or offset != rows[0][1] or feed.date() != day:
                raise ValueError(f"Unexpected symbol, date or format on {day}")
            s.update(files=1, rows=n, extra_keys=extra, negative_gamma=neg, nonpositive_iv=no_iv)
            if not start <= captured < end:
                continue
            eligible.append(row)
            s.update(
                in_hours=1,
                with_0dte=int(today > 0),
                with_1_to_7=int(dated > 0),
                duplicate_files=int(extra > 0),
                feed_after_capture=int(feed > captured),
            )
            delays[group].append((captured - feed).total_seconds())
            minute = feed.astimezone(ET).replace(second=0, microsecond=0)
            if minute in prices and minute - timedelta(minutes=15) in prices:
                s["matched_minutes"] += 1
                for shift in [0, 15]:
                    low, high = prices[minute - timedelta(minutes=shift)]
                    s[f"within_cent_lag_{shift}"] += int(low - 0.01 <= spot <= high + 0.01)
        if not eligible:
            continue
        s["in_hours_dates"] += 1
        if futures and day == date(2026, 12, 15):
            examples["Dec 15 ES"] = es_check(db, eligible, day, futures)
        if symbol == "SPY":
            if s["duplicate_files"]:
                raise ValueError("SPY paired-strike check requires unique series keys")
            changes(db, start, end, s)
            for post, ticker, _ in CASES:
                t = clock(post)
                if ticker != symbol or t.date() != day:
                    continue
                # Diagnostic only, no execution assumed. Require BOTH clocks before the post.
                before = [r for r in eligible if max(r[2], r[3]) < t]
                if before:
                    r = before[-1]
                    examples[t.isoformat()] = {
                        "feed": r[2].astimezone(ET).isoformat(),
                        "capture": r[3].astimezone(ET).isoformat(),
                        "spot": r[4],
                        "age_min": round((t - r[2]).total_seconds() / 60, 2),
                        "levels": level_check(db, r, before[-2] if len(before) > 1 else None),
                    }
    db.close()
    for k, times in delays.items():
        stats[k]["median_capture_minus_feed_seconds"] = round(median(times), 2)
    return {"symbol": symbol, "by_stamp_format": stats, "post_checks": examples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--symbol", choices=DIGESTS, default="SPY")
    parser.add_argument("--prices", type=Path, help="optional SPY minute CSV.gz")
    parser.add_argument("--recovered", type=Path, help="optional older versions listed in the TSV")
    parser.add_argument("--futures", type=Path, help="optional Model 7 folder with ESH27")
    args = parser.parse_args()
    if args.prices and args.symbol != "SPY":
        parser.error("Only SPY prices can be cross-checked")
    if args.futures and args.symbol != "SPX":
        parser.error("Only SPX can be checked against ESH27")
    prices = bars(args.prices) if args.prices else {}
    result = audit(args.archive, args.symbol, prices, args.recovered, args.futures)
    print(json.dumps(result, indent=2))
