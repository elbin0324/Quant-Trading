"""Replay completed Model 1 SPY decisions on ordered historical SPY last prices."""

import argparse
import csv
import io
import math
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .output import dump, save
from .sp_study import money, spy_cash

TOLERANCE = 6
STALE = 60
CENT = Decimal("0.01")
STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", re.ASCII)
ACTION = ("date", "policy", "side", "entry_at", "horizon", "stop_cents", "target_cents")
DETAILS = (
    "entry_time",
    "entry_lag_seconds",
    "entry_price",
    "max_gap_seconds",
    "max_flat_seconds",
    "exit_time",
    "exit_print",
    "exit_price",
    "reason",
    "snapshot_gross",
    "fees",
    "impact",
    "snapshot_net",
    "difference",
)


def _whole(value):
    number = Decimal(str(value))
    if not number.is_finite() or number != number.to_integral_value():
        raise ValueError
    return int(number)


def _decision(trade, index):
    try:
        day = trade["date"]
        if date.fromisoformat(day).isoformat() != day or not trade["policy"].strip():
            raise ValueError
        row = dict(date=day, policy=trade["policy"])
        for key in ("side", "entry_at", "horizon"):
            row[key] = _whole(trade[key])
        if (
            row["side"] not in (-1, 1)
            or not 0 <= row["entry_at"] < row["entry_at"] + row["horizon"] <= 390
        ):
            raise ValueError
        for key in ("stop_cents", "target_cents"):
            width = trade[key]
            row[key] = None if width in (None, "") else _whole(width)
            if row[key] is not None and row[key] <= 0:
                raise ValueError
        row["minute_net"] = float(trade["net"])
        if not math.isfinite(row["minute_net"]):
            raise ValueError
    except (AttributeError, InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid completed trade at position {index}") from exc
    status = "missing_date" if "2021" <= day[:4] <= "2025" else "outside_window"
    return row | dict(status=status, matched=False) | dict.fromkeys(DETAILS)


def _sessions(source):
    """Validate the sorted archive in one pass. Keep one day of sub-cent prices."""
    day, marks = None, []
    with source.open(encoding="ascii", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != ["timestamp", "spy_price"]:
            raise ValueError("Expected timestamp,spy_price")
        for fields in rows:
            try:
                stamp, raw = fields
                if not STAMP.fullmatch(stamp):
                    raise ValueError
                ts = datetime.fromisoformat(stamp)
                value = Decimal(raw)
                if not time(9, 30) <= ts.time() <= time(16) or not value.is_finite() or value <= 0:
                    raise ValueError
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f"Invalid SPY snapshot at row {rows.line_num}") from exc
            if marks and ts <= marks[-1][0]:
                raise ValueError(f"Expected strictly increasing snapshots at row {rows.line_num}")
            if marks and stamp[:10] != day:
                yield day, marks
                marks = []
            if not marks or value != marks[-1][1]:
                flat_since = ts
            day = stamp[:10]
            marks.append((ts, value, (ts - flat_since).seconds))
    if marks:
        yield day, marks


def _mark(row, marks):
    start = datetime.combine(date.fromisoformat(row["date"]), time(9, 30))
    scheduled = start + timedelta(minutes=row["entry_at"])
    deadline = scheduled + timedelta(minutes=row["horizon"])
    i = bisect_left(marks, (scheduled,))
    if i == len(marks) or (marks[i][0] - scheduled).seconds > TOLERANCE:
        row["status"] = "missing_entry"
        return

    ts, entry, flat = marks[i]
    row.update(
        entry_time=ts.time().isoformat(),
        entry_lag_seconds=(ts - scheduled).seconds,
        entry_price=float(entry),
        max_gap_seconds=0,
        max_flat_seconds=flat,
    )
    if flat >= STALE:
        row["status"] = "stale_entry"
        return

    side = row["side"]
    stop = row["stop_cents"] * CENT if row["stop_cents"] else None
    target = row["target_cents"] * CENT if row["target_cents"] else None
    previous = ts
    for j in range(i + 1, len(marks)):
        ts, price, flat = marks[j]
        gap = (ts - previous).seconds
        row["max_gap_seconds"] = max(row["max_gap_seconds"], gap)
        if gap > TOLERANCE:
            row["status"] = "gap"
            return
        row["max_flat_seconds"] = max(row["max_flat_seconds"], flat)
        if flat >= STALE:
            row["status"] = "stale_hold"
            return
        previous = ts
        move = side * (price - entry)
        if stop is not None and move <= -stop:
            reason, exit_price = "stop", price
        elif target is not None and move >= target + CENT:
            reason, exit_price = "target", entry + side * target
        elif ts >= deadline:
            # Even a sub-cent overshoot at expiry cannot improve on the limit.
            reason = "time"
            exit_price = entry + side * target if target is not None and move > target else price
        else:
            continue
        cash = spy_cash(float(entry), float(exit_price), side)
        row.update(
            status="matched",
            matched=True,
            reason=reason,
            exit_time=ts.time().isoformat(),
            exit_print=float(price),
            exit_price=float(exit_price),
            snapshot_gross=cash["gross"],
            fees=cash["fees"],
            impact=cash["impact"],
            snapshot_net=cash["net"],
            difference=money(cash["net"] - row["minute_net"]),
        )
        return
    row["status"] = "missing_exit"


def _summary(rows):
    matched = [r for r in rows if r["matched"]]
    unmatched = [r for r in rows if not r["matched"]]
    in_window = sum(r["status"] != "outside_window" for r in rows)

    def total(group, key):
        return money(math.fsum(r[key] for r in group)) if group else None

    return dict(
        scheduled=len(rows),
        in_window=in_window,
        matched=len(matched),
        unmatched=len(unmatched),
        coverage=len(matched) / len(rows) if rows else None,
        window_coverage=len(matched) / in_window if in_window else None,
        minute_net=total(matched, "minute_net"),
        snapshot_net=total(matched, "snapshot_net"),
        difference=total(matched, "difference"),
        unmatched_minute_net=total(unmatched, "minute_net"),
        statuses=dict(Counter(r["status"] for r in rows)),
        exits=dict(Counter(r["reason"] for r in matched)),
    )


def replay(ledger: list[dict], source: Path) -> tuple[dict, list[dict]]:
    """Reprice fixed decisions independently, keeping every input row in order."""
    rows = [_decision(trade, i) for i, trade in enumerate(ledger, 1)]
    by_day = defaultdict(list)
    years = {str(year): [] for year in range(2020, 2027)}
    for row in rows:
        years.setdefault(row["date"][:4], []).append(row)
        if row["status"] != "outside_window":
            by_day[row["date"]].append(row)
    if by_day:
        for day, marks in _sessions(source):
            for row in by_day.get(day, ()):
                _mark(row, marks)
    return _summary(rows) | {"years": {y: _summary(group) for y, group in years.items()}}, rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        with args.ledger.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            header = reader.fieldnames or []
            if len(set(header)) != len(header) or not {*ACTION, "net"} <= set(header):
                raise ValueError(f"Expected unique columns including {ACTION} and net")
            ledger = list(reader)
            if any(None in row or None in row.values() for row in ledger):
                raise ValueError("Ragged trade ledger")
        summary, rows = replay(ledger, args.source)
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, [*ACTION, "minute_net", "status", "matched", *DETAILS])
        writer.writeheader()
        writer.writerows(rows)
        args.out.mkdir(parents=True, exist_ok=True)
        trades, report = args.out / "trades.csv", args.out / "summary.json"
        for path in (trades, report):
            for target in (path, path.with_name(path.name + ".partial")):
                if target.exists() and (
                    target.samefile(args.ledger) or target.samefile(args.source)
                ):
                    raise ValueError("Output would overwrite an input")
        save(trades, output.getvalue())
        save(report, dump(summary))
        print(f"Matched {summary['matched']} of {len(rows)} trades. See {report}")
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
