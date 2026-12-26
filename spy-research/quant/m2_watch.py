"""One-second research clock for an ES recording. Never connects to a broker."""

from __future__ import annotations

import argparse
import json
import time
from datetime import date, datetime, timedelta
from math import isfinite, nan
from pathlib import Path
from zoneinfo import ZoneInfo

from . import m2_fit
from .m2_record import HEADER
from .m2_sim import Attempt, Clock, Limits, read, sessions

NY = ZoneInfo("America/New_York")


def decision(row, model):
    if model["variant"] == "two":
        from . import m2_twoside as algo
        from .m2_pair import transform

        risk = transform(row, False)["risk"]
        score = algo.score(model, row["features"], risk)
        order = transform(row, score["fade"])
    else:
        algo = m2_fit
        risk = row["risk"]
        score = algo.score(model, row["features"], risk)
        order = row
    attribution = algo.explain(model, row["features"], risk)
    return order, score, attribution


class Monitor:
    def __init__(self, day, model, *, rank_only=False, activity=False):
        if activity and (rank_only or model["variant"] != "two"):
            raise ValueError("Activity diagnostics require the paired model alone")
        self.activity = activity
        if (
            model["year"] != int(day[:4])
            or model["asof"] >= day
            or date.fromisoformat(day).isoformat() != day
        ):
            raise ValueError("Require same-year coefficients trained on earlier sessions")
        if day not in sessions(day[:4] + "-01-01", day[:4] + "-12-31"):
            raise ValueError("Choose a standard full CMES session")
        self.clock = Clock()
        self.day = day
        self.model = model
        self.limits = Limits()
        self.pending = None
        self.rank_only = rank_only
        self.candidates = 0
        self.ledger = []

    def _close(self, result):
        self.limits.record(result)
        row = self.pending.row
        self.ledger.append({k: v for k, v in row.items() if k != "features"} | result)
        self.pending = None
        return result

    def tick(self, s, quote=None):
        setup = self.clock.tick(s, quote)
        report = {}
        if self.pending:
            out = None
            if s >= self.pending.limit:
                out = self.pending.finish()
            elif quote is not None:
                out = self.pending.advance(s, quote[0])
            if out is not None:
                report["result"] = self._close(out)
        if setup:
            self.candidates += 1
            row, score, why = decision(setup, self.model)
            report["setup"] = {k: v for k, v in row.items() if k != "features"}
            report["forecast"] = score
            report["attribution"] = why
            if self.pending or not self.limits.allows(s):
                report["decision"] = "blocked by position or daily limits"
            elif self.activity and not score["activity"]:
                report["decision"] = "below conditional activity cutoff"
            elif not self.activity and not score["ranked"]:
                report["decision"] = "below rank cutoff"
            elif not (self.activity or self.rank_only or score["eligible"]):
                report["decision"] = "no predicted net edge"
            else:
                report["decision"] = "simulate"
                self.pending = Attempt(
                    dict(row, expected=score["net"], rank=score["rank"], date=self.day)
                )
        return report

    def status(self):
        clock = self.clock
        pending = self.pending
        unresolved = bool(self.ledger and self.ledger[-1]["reason"] == "unresolved")
        return dict(
            day=self.day,
            s=clock.now,
            mode="research activity"
            if self.activity
            else "research rank only"
            if self.rank_only
            else "cost gate",
            watch=clock.status(),
            age=None if clock.seen < 0 else clock.now - clock.seen,
            candidates=self.candidates,
            realized_net=self.limits.net,
            locked=self.limits.locked,
            state=(
                "unresolved"
                if unresolved
                else "flat"
                if not pending
                else "pending"
                if pending.entry_s < 0
                else "open"
            ),
            fills=self.limits.fills + int(unresolved) + int(bool(pending and pending.entry_s >= 0)),
        )


def parse(line, opening):
    stamp, *values = line.rstrip("\r\n").split(",")
    dt = datetime.fromisoformat(stamp)
    if dt.utcoffset() != timedelta(0) or dt.microsecond or len(values) != 4:
        raise ValueError("Expected UTC whole-second timestamp and ES,NQ,RTY,VIX")
    prices = tuple(float(p) if p else nan for p in values)
    if not all(isfinite(p) and 1000 <= p <= 100000 and p % 0.25 == 0 for p in prices[:2]):
        raise ValueError("Expected current ES and NQ quarter-point prices")
    for i, low, high in ((2, 100, 10000), (3, 0.01, 200)):
        if values[i] and not (low <= prices[i] <= high):
            raise ValueError("Invalid optional price")
    return int(dt.timestamp()) - opening, prices


def rows(path, opening):
    if path.suffix == ".npy":
        for s, *p in read(path).tolist():
            yield int(s), p
        return
    with path.open(encoding="utf-8") as f:
        if f.readline().strip() != HEADER:
            raise ValueError("Unrecognized recorder header")
        for line in f:
            if not line.endswith("\n"):
                raise ValueError("Incomplete recording")
            yield parse(line, opening)


def replay(monitor, records, until=82799, emit=None):
    """Check every scheduled second including seconds with no record. No interpolation."""
    iterator = iter(records)
    nxt = next(iterator, None)
    for s in range(until + 1):
        if nxt and nxt[0] < s:
            raise ValueError("Duplicate, wrong-session or out-of-order observation")
        quote = nxt[1] if nxt and nxt[0] == s else None
        event = monitor.tick(s, quote)
        if event and emit:
            emit(monitor.status() | event)
        if quote is not None:
            nxt = next(iterator, None)
    if until == 82799:
        if nxt:
            raise ValueError("Observation beyond end of session")
        if monitor.pending:
            monitor._close(monitor.pending.finish())
    return monitor.status()


def follow(monitor, path, opening, emit):
    """Tail in receipt order. Never backdate an observation to a missed deadline."""
    with path.open(encoding="utf-8") as f:
        if f.readline().strip() != HEADER:
            raise ValueError("Unrecognized recorder header")
        previous = -1
        while True:
            now = time.time()
            s = int(now) - opening
            if s >= 82800:
                if monitor.pending:
                    monitor._close(monitor.pending.finish())
                return monitor.status()
            if s < 0:
                raise ValueError("Start follow during the requested session")
            if monitor.clock.now >= 0 and s > monitor.clock.now + 1:
                raise ValueError("Missed one-second deadline. Replay saved file offline.")
            if s <= monitor.clock.now:
                raise ValueError("Clock failed to advance")
            latest = None
            while True:
                offset = f.tell()
                line = f.readline()
                if not line.endswith("\n"):
                    f.seek(offset)
                    break
                stamp, prices = parse(line, opening)
                if stamp <= previous or stamp < 0 or stamp >= 82800 or stamp > s:
                    raise ValueError("Unexpected receipt time")
                previous = stamp
                if stamp >= s - 1:
                    latest = prices
            if int(time.time()) - opening != s:
                raise ValueError("Clock fell behind while reading file. Start a fresh capture.")
            event = monitor.tick(s, latest)
            emit(monitor.status() | event)
            time.sleep(max(0, opening + s + 1.25 - time.time()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--day", required=True, help="Eastern session end date YYYY-MM-DD")
    p.add_argument("--model", type=Path, required=True)
    p.add_argument(
        "--rank-only", action="store_true", help="Diagnostic ignoring absolute cost hurdle"
    )
    p.add_argument("--activity", action="store_true", help="Research-only paired activity control")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--follow", action="store_true", help="Follow a current read-only CSV")
    group.add_argument("--until", type=int, help="Replay through second N after prior 18:00 ET")
    args = p.parse_args()
    if args.until is not None and not 0 <= args.until < 82800:
        p.error("Expected 0–82799")
    opening = int(
        (datetime.fromisoformat(args.day).replace(tzinfo=NY) - timedelta(hours=6)).timestamp()
    )
    if args.path.suffix == ".npy" and args.path.stem != args.day:
        p.error("Observation file must be named for the requested session date")
    module = m2_fit
    if json.loads(args.model.read_text())["variant"] == "two":
        from . import m2_twoside as module
    monitor = Monitor(
        args.day, module.load(args.model), rank_only=args.rank_only, activity=args.activity
    )

    def emit(value):
        print(json.dumps(value, allow_nan=False), flush=True)

    if args.follow:
        if args.path.suffix != ".csv":
            p.error("Follow the active recorder CSV")
        state = follow(monitor, args.path, opening, emit)
    else:
        state = replay(
            monitor, rows(args.path, opening), 82799 if args.until is None else args.until, emit
        )
    emit(dict(summary=state, ledger=monitor.ledger))


if __name__ == "__main__":
    main()
