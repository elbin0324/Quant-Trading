"""Independent ES trade-linked quote sensitivity for a fixed Model 2 schedule."""

import argparse
import csv
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import USD, segment
from .output import dump, save

DAYS = tuple(f"2026-05-{d:02d}" for d in (1, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15))
STRATEGIES = ("selected", "ranked", "first")
FIELDS = {"date", "s", "strategy", "side", "entry_s", "exit_s", "entry", "exit", "net"}
OFFSET = 7 * 3600  # Local clock inferred Central, session starts 17:00 CT previous day.
FEE = 1.22
TICK = 0.25
LIMIT = 4


@dataclass
class Seconds:
    s: np.ndarray
    last: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    counts: np.ndarray


def _load(folder, day):
    """Collapse consecutive ties without sorting or assuming subsecond timestamps."""
    if day != date.fromisoformat(day).isoformat():
        raise ValueError("Expected YYYY-MM-DD")
    data = pd.read_csv(folder / f"{day}.csv")
    if (
        list(data) != ["timestamp", "last", "bid", "ask", "volume"]
        or data.empty
        or not isinstance(data.index, pd.RangeIndex)
    ):
        raise ValueError(f"Expected nonempty ES trade file for {day}")
    values = data[["last", "bid", "ask", "volume"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or np.any(values <= 0):
        raise ValueError(f"Invalid trade fields on {day}")
    last, bid, ask, volume = values.T
    if (values[:, :3] * 4 % 1).any() or (volume % 1).any():
        raise ValueError(f"Off-grid trade fields on {day}")
    raw = data.timestamp.to_numpy()
    start = np.r_[0, np.flatnonzero(raw[1:] != raw[:-1]) + 1]
    times = pd.to_datetime(raw[start], format="%Y-%m-%d %H:%M:%S")
    if not (times.strftime("%Y-%m-%d %H:%M:%S") == raw[start]).all():
        raise ValueError(f"Expected whole seconds on {day}")
    s = (times - pd.Timestamp(day)).to_numpy(dtype="timedelta64[s]").astype(int) + OFFSET
    if s[0] < OFFSET or s[-1] >= 82800 or (np.diff(s) <= 0).any():
        raise ValueError(f"Incorrect date or nonmonotone trade file for {day}")
    stop = np.r_[start[1:], len(raw)]
    return Seconds(s, last[stop - 1], bid[start], ask[start], stop - start)


def one_second(folder: Path, day: str, tos: np.ndarray) -> np.ndarray:
    """At t use the last ES trade in second t-1 and latest TOS row in [t-4,t)."""
    tape = _load(folder, day)
    if tos.ndim != 2 or tos.shape[1] != 5:
        raise ValueError("Expected five TOS columns")
    if not len(tos):
        return np.empty((0, 5))
    times = tos[:, 0]
    if (
        not np.isfinite(times).all()
        or (times % 1).any()
        or times[0] < 0
        or times[-1] >= 82800
        or (np.diff(times) <= 0).any()
    ):
        raise ValueError("Invalid TOS clock")
    s = tape.s + 1
    i = np.searchsorted(times, s, side="left") - 1
    use = (s < 82800) & (i >= 0) & (s - times[i] <= LIMIT)
    return np.column_stack((s[use], tape.last[use], tos[i[use], 2:]))


def _leg(tape, s, buy):
    if tape is None:
        return {"status": "missing_file"}, None
    if not segment(s):
        return {"status": "closed"}, None
    i = np.searchsorted(tape.s, s, side="right")
    if i == len(tape.s) or tape.s[i] - s > LIMIT:
        return {"status": "no_print"}, None
    debug = {"delay": int(tape.s[i] - s), "prints_in_second": int(tape.counts[i])}
    if segment(tape.s[i]) != segment(s):
        return dict(debug, status="closed"), None
    if tape.ask[i] <= tape.bid[i]:
        return dict(debug, status="locked_or_crossed"), None
    return dict(debug, status="ok"), float(tape.ask[i] if buy else tape.bid[i])


def _score(tape, row):
    side = int(row["side"])
    start, end = int(row["entry_s"]), int(row["exit_s"])
    net = float(row["net"])
    if (
        side not in (-1, 1)
        or not 0 <= int(row["s"]) < start < end < 82800
        or not math.isfinite(net)
        or not all(0 < float(row[f]) < math.inf for f in ("entry", "exit"))
    ):
        raise ValueError("Invalid closed trade")
    entry, a = _leg(tape, start, side == 1)
    exit_leg, b = _leg(tape, end, side == -1)
    trade = dict(
        date=row["date"],
        strategy=row["strategy"],
        s=int(row["s"]),
        side=side,
        entry_s=start,
        exit_s=end,
        entry=entry,
        exit=exit_leg,
        original_net=net,
        quote_net=None,
        stress_net=None,
    )
    if a is None or b is None:
        return dict(trade, status="missing_leg")
    if start + entry["delay"] >= end + exit_leg["delay"]:
        return dict(trade, status="overlap")
    gross = (b - a) * side * USD
    return dict(
        trade,
        status="matched",
        quote_net=round(gross - FEE, 2),
        stress_net=round(gross - FEE - 2 * TICK * USD, 2),
    )


def _summary(rows):
    matched = [x for x in rows if x["status"] == "matched"]
    reasons = Counter()
    for x in rows:
        if x["status"] == "overlap":
            reasons["overlap"] += 1
        for leg in ("entry", "exit"):
            if x[leg]["status"] != "ok":
                reasons[leg + "_" + x[leg]["status"]] += 1
    result = dict(
        scheduled=len(rows),
        matched=len(matched),
        unmatched=len(rows) - len(matched),
        reasons=dict(reasons),
    )
    for field in ("original_net", "quote_net", "stress_net"):
        result[field] = round(math.fsum(x[field] for x in matched), 2) if matched else None
    return result


def check(folder: Path, ledger: Path):
    by_day = defaultdict(list)
    excluded = {k: Counter() for k in STRATEGIES}
    with ledger.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        if not FIELDS.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("Expected unique Model 2 ledger fields")
        for row in reader:
            if row["date"] in DAYS and row["strategy"] in STRATEGIES:
                if row.get("reason") in ("cancel", "unresolved"):
                    excluded[row["strategy"]][row["reason"]] += 1
                else:
                    by_day[row["date"]].append(row)
    trades = []
    missing = [day for day in DAYS if not (folder / f"{day}.csv").is_file()]
    for day in sorted(by_day):
        tape = None if day in missing else _load(folder, day)
        trades.extend(_score(tape, row) for row in by_day[day])
    return dict(
        days=DAYS,
        missing_files=missing,
        excluded_attempts=excluded,
        round_trip_fee=FEE,
        max_delay_s=LIMIT,
        note="Fixed schedules. Trade-linked ES quotes, one MES equivalent. Totals on matched trades only.",
        strategies={k: _summary([t for t in trades if t["strategy"] == k]) for k in STRATEGIES},
        trades=trades,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.resolve() == args.ledger.resolve() or args.out.resolve() in {
        (args.folder / f"{d}.csv").resolve() for d in DAYS
    }:
        parser.error("Output path would overwrite an input")
    report = check(args.folder, args.ledger)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, dump(report))
    print(dump(report["strategies"]))


if __name__ == "__main__":
    main()
