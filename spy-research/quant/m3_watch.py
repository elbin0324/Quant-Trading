"""Step a historical session one second at a time, including idle seconds. No broker."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from math import isclose
from pathlib import Path

from .m2_sim import Limits, sessions
from .m3_daily import past
from .m3_engine import Engine, features
from .m3_evaluate import read_json, trading_limit
from .m3_exits import Attempt
from .m3_fit import score
from .m3_replay import context, days_from, tape
from .m3_train import quarter


class Monitor:
    """Route a snapshot to the detector and independently simulate one pending order."""

    def __init__(self, day, model, daily=(), activity=False):
        if (
            quarter(day) != model["asof"]
            or model["trained_through"] >= model["asof"]
            or model["variant"] != "full"
            or day not in sessions()
        ):
            raise ValueError("Expected a full session with the matching earlier fit")
        self.engine = Engine(daily)
        self.model = model
        self.activity = activity
        self.pending = None
        self.limits = Limits()
        self.rows = []

    def close(self, result):
        trading_limit(self.limits, result)
        self.rows.append(self.pending.row | result)
        self.pending = None
        return result

    def tick(self, s, quote=None, **context):
        e = self.engine.tick(s, quote, **context)
        log = {}
        if self.pending:
            if s >= self.pending.limit:
                log["result"] = self.close(self.pending.finish())
            elif quote is not None:
                result = self.pending.advance(s, quote[0])
                if result:
                    log["result"] = self.close(result)
        if e:
            scores = [score(self.model, features(e, p), p["risk"]) for p in e["plans"]]
            i = max(range(len(scores)), key=lambda j: scores[j]["rank"])
            choice = scores[i]
            row = {k: e[k] for k in ("s", "mark", "side", "family", "level", "price")}
            row.update(e["plans"][i])
            row["forecast"] = choice["net"]
            log.update(decision=row, scores=scores, area=e["detail"])
            if (
                self.pending is None
                and self.limits.allows(s)
                and choice["ranked" if self.activity else "eligible"]
            ):
                self.pending = Attempt(row)
                log["submitted_in_simulation"] = True
        return log

    def finish(self):
        if self.pending:
            self.close(self.pending.finish())
        return self.rows


def walk(day, model, *, data=Path("data"), activity=False, emit=False):
    import numpy as np

    feed, _ = tape(data, day, False)
    bars = context(data, "m3bars", day)
    prior = {int(m) + 1: tuple(v) for m, *v in bars.tolist()} if bars is not None else {}
    array = context(data, "m3walls", day)
    walls = (
        {i: tuple(r) for i, r in enumerate(array.tolist()) if np.isfinite(r).all()}
        if array is not None
        else {}
    )
    monitor = Monitor(day, model, past(data, day), activity)
    quotes = iter(feed.tolist())
    sample = next(quotes, None)
    for s in range(82800):
        if sample and sample[0] == s:
            k = (s - 55800) // 300
            log = monitor.tick(
                s,
                sample[1:],
                completed=prior.get(s // 60),
                wall=walls.get(k),
                prev_wall=walls.get(k - 1),
            )
            sample = next(quotes, None)
        else:
            log = monitor.tick(s)
        if emit and log:
            print(json.dumps(dict(s=s, **log), allow_nan=False))
    return monitor.finish(), monitor.engine.count["opportunities"]


def compare(job):
    day, dst, data, expected = job
    model = read_json(dst / "fits" / f"{quarter(day)}-full.json")
    rows, n = walk(day, model, data=data, activity=True)
    if len(rows) != len(expected):
        raise ValueError(f"Attempt mismatch {day}")
    for r, t in zip(rows, expected):
        for k, v in r.items():
            if isinstance(v, float) and isclose(v, t[k], abs_tol=1e-9):
                continue
            if t[k] != v:
                raise ValueError(f"{day} {k} differs for signal {r['s']}")
        if r["forecast"] > 0:
            raise ValueError(
                "Activity includes a profitable forecast. Check positive policy separately."
            )
    return len(rows), n


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--dst", type=Path, default=Path("artifacts/model3"))
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--day")
    mode.add_argument("--compare", action="store_true")
    p.add_argument("--activity", action="store_true")
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    if args.compare:
        observed = [d for d in days_from(args.data) if d >= "2021"]
        grouped = {d: [] for d in observed}
        for row in read_json(args.dst / "ledgers.json.gz")["activity"]:
            grouped[row["date"]].append(row)
        for r in read_json(args.dst / "audit.json"):
            if r["policy"] == "activity":
                grouped[r["date"]].append(r)
        tasks = [
            (d, args.dst, args.data, sorted(grouped[d], key=lambda r: r["s"])) for d in observed
        ]
        count = total = 0
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for i, (nr, n) in enumerate(pool.map(compare, tasks, chunksize=3), 1):
                count += nr
                total += n
                if i % 200 == 0:
                    print(i, count, total, flush=True)
        print(
            json.dumps(
                dict(
                    sessions=len(tasks),
                    clock_seconds=len(tasks) * 82800,
                    opportunities=total,
                    attempts=count,
                )
            )
        )
    else:
        if args.day not in sessions():
            raise ValueError("Choose a full study session")
        model = read_json(args.dst / "fits" / f"{quarter(args.day)}-full.json")
        rows, n = walk(args.day, model, data=args.data, activity=args.activity, emit=True)
        print(json.dumps(dict(decisions=n, attempts=rows)))


if __name__ == "__main__":
    main()
