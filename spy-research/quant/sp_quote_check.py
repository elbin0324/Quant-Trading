"""Check scheduled SPY fills against a local historical NBBO stream."""

import argparse
import csv
import io
import math
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .output import dump, save
from .sp_setup import NY
from .sp_study import SIZE, money, spy_cash

CLOCK = ZoneInfo(NY)
LAGS = {"base": 1, "stress": 2}
IMPACT = 0.01
MAX_AGE = timedelta(seconds=1)
TRADE_FIELDS = ("date", "model", "side", "entry_time", "exit_time", "net")
QUOTE_HEADER = ["timestamp", "bid", "ask", "bid_size", "ask_size"]
STAMP = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(?:Z|\+00:00)")


def schedule(source):
    rows = csv.DictReader(source)
    fields = rows.fieldnames or []
    if not set(TRADE_FIELDS) <= set(fields) or len(fields) != len(set(fields)):
        raise ValueError(f"Expected unique columns including {TRADE_FIELDS}")
    for row in rows:
        try:
            trade = {key: row[key] for key in TRADE_FIELDS}
            trade["side"] = int(row["side"])
            trade["net"] = float(row["net"])
            if (
                None in row
                or not row["model"].strip()
                or trade["side"] not in (-1, 1)
                or not math.isfinite(trade["net"])
            ):
                raise ValueError
            day = date.fromisoformat(row["date"])
            legs = []
            for field in ("entry_time", "exit_time"):
                if not re.fullmatch(r"\d\d:\d\d(?::\d\d)?", row[field]):
                    raise ValueError
                local = datetime.combine(day, time.fromisoformat(row[field]), tzinfo=CLOCK)
                if local.utcoffset() != local.replace(fold=1).utcoffset():
                    raise ValueError
                legs.append(local.astimezone(UTC))
            if legs[0] >= legs[1]:
                raise ValueError
        except (TypeError, AttributeError, ValueError) as exc:
            raise ValueError(f"Invalid trade at row {rows.line_num}") from exc
        yield trade, legs


def snapshots(source, targets):
    """Single pass, retaining only the latest state strictly before each arrival."""
    rows = csv.reader(source)
    if next(rows, None) != QUOTE_HEADER:
        raise ValueError(f"Expected {','.join(QUOTE_HEADER)}")
    pending = sorted(set(targets), reverse=True)
    result = {}
    last = previous = None
    for row in rows:
        match = STAMP.fullmatch(row[0]) if len(row) == 5 else None
        if not match:
            raise ValueError(f"Expected five columns and UTC timestamp at row {rows.line_num}")
        # Arrivals and max age have whole-second precision. Keep nanoseconds
        # separate to order updates and detect ties without rounding.
        second = datetime.fromisoformat(match[1]).replace(tzinfo=UTC)
        instant = second, int((match[2] or "").ljust(9, "0"))
        if previous and instant < previous:
            raise ValueError(f"Quotes out of order at row {rows.line_num}")
        while pending and pending[-1] <= second:
            result[pending.pop()] = last
        last = second, row, instant == previous
        previous = instant
    for arrival in pending:
        result[arrival] = last
    return result


def leg(snapshot, arrival, buy):
    if snapshot is None:
        return "missing", None
    second, row, ambiguous = snapshot
    if arrival - second > MAX_AGE:
        return "stale", None
    if ambiguous:
        return "ambiguous", None
    try:
        bid, ask = map(float, row[1:3])
        bid_size, ask_size = map(int, row[3:])
    except ValueError:
        return "invalid", None
    if not (0 < bid < math.inf and 0 < ask < math.inf and min(bid_size, ask_size) > 0):
        return "invalid", None
    if bid >= ask:
        return "locked_or_crossed", None
    if (ask_size if buy else bid_size) < SIZE:
        return "insufficient_size", None
    if not buy and bid <= IMPACT:
        return "invalid", None
    return "ok", ask if buy else bid


def check(trades, quotes):
    planned = list(schedule(trades))
    if not planned:
        raise ValueError("No scheduled trades")
    states = snapshots(
        quotes,
        (t + timedelta(seconds=s) for _, legs in planned for t in legs for s in LAGS.values()),
    )
    ledger = []
    groups = defaultdict(list)
    for trade, times in planned:
        side = trade["side"]
        row = dict(trade)
        for scenario, delay in LAGS.items():
            prices = []
            for name, t, direction in zip(("entry", "exit"), times, (side, -side), strict=True):
                arrival = t + timedelta(seconds=delay)
                state = states[arrival]
                status, price = leg(state, arrival, direction == 1)
                prefix = f"{scenario}_{name}"
                row[prefix + "_arrival"] = arrival.isoformat()
                row[prefix + "_quote"] = state[1][0] if state else None
                row[prefix + "_status"] = status
                row[prefix + "_touch"] = price
                if price is not None:
                    _, bid, ask, bid_size, ask_size = state[1]
                    row[prefix + "_spread"] = round(float(ask) - float(bid), 9)
                    row[prefix + "_shares"] = int(ask_size if direction == 1 else bid_size)
                else:
                    row[prefix + "_spread"] = row[prefix + "_shares"] = None
                prices.append(price)
            cash = spy_cash(*prices, side, friction=IMPACT) if None not in prices else {}
            for key in ("entry", "exit", "fees", "net"):
                row[f"{scenario}_{key}"] = cash.get(key)
        row["matched"] = all(row[f"{s}_net"] is not None for s in LAGS)
        ledger.append(row)
        groups[row["model"]].append(row)

    summary = dict(
        shares=SIZE,
        lag_seconds=LAGS,
        max_age_seconds=MAX_AGE.total_seconds(),
        impact_usd_per_share_per_leg=IMPACT,
        models={},
    )
    for name, rows in groups.items():
        matched = [r for r in rows if r["matched"]]
        reasons = Counter(
            v for r in rows for k, v in r.items() if k.endswith("_status") and v != "ok"
        )
        totals = {
            key: money(math.fsum(r[key] for r in matched)) if matched else None
            for key in ("net", "base_net", "stress_net")
        }
        summary["models"][name] = dict(
            scheduled=len(rows),
            matched=len(matched),
            unmatched=len(rows) - len(matched),
            rejected_legs=reasons,
            matched_usd=totals,
        )
    return ledger, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trades", type=Path)
    parser.add_argument("quotes", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    ledger_file = args.out / "trades.csv"
    report_file = args.out / "summary.json"
    try:
        for path in (ledger_file, report_file):
            for target in (path, path.with_name(path.name + ".partial")):
                if target.exists() and (
                    target.samefile(args.trades) or target.samefile(args.quotes)
                ):
                    raise ValueError("Output would overwrite an input")
        with (
            args.trades.open(newline="", encoding="utf-8-sig") as trades,
            args.quotes.open(newline="", encoding="utf-8-sig") as quotes,
        ):
            ledger, summary = check(trades, quotes)
        args.out.mkdir(parents=True, exist_ok=True)
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=ledger[0].keys())
        writer.writeheader()
        writer.writerows(ledger)
        save(ledger_file, stream.getvalue())
        save(report_file, dump(summary))
        print(f"Checked {len(ledger)} simulated trades. See {report_file}")
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
