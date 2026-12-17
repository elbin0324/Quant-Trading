"""Model 2 causal clock, episode execution and session risk limits. No broker."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from math import isfinite
from pathlib import Path

import numpy as np

START = "2020-01-01"
END = "2026-12-11"
SEGMENTS = ((0, 80100), (81000, 82800))  # 18:00 ET to 16:15, 16:30 to 17:00
MAX_GAP = 10
COST = 3.72
USD = 5.0


@lru_cache(maxsize=16)
def sessions(start=START, end=END):
    import exchange_calendars as xc

    c = xc.get_calendar("CMES", start=start[:4] + "-01-01", end=end[:4] + "-12-31")
    z = c.schedule.loc[start:end]
    # CMES omits some reduced July 3 closes. Require a normal equity day too.
    ny = xc.get_calendar("XNYS", start=start[:4] + "-01-01", end=end[:4] + "-12-31").schedule
    full = set(ny.index[(ny.close - ny.open).dt.total_seconds() == 23400])
    return tuple(
        d.date().isoformat()
        for d, r in z.iterrows()
        if d in full and (r.close - r.open).total_seconds() == 82800
    )


def read(path: Path):
    a = np.load(path, allow_pickle=False)
    if a.ndim != 2 or a.shape[1] != 5 or not len(a):
        raise ValueError("Expected five observation fields")
    s = a[:, 0]
    if (
        not np.isfinite(a[:, :3]).all()
        or s[0] < 0
        or s[-1] >= 82800
        or (s != np.floor(s)).any()
        or (np.diff(s) <= 0).any()
        or (a[:, 1:3] < 1000).any()
        or (a[:, 1:3] > 100000).any()
        or (a[:, 1:3] * 4 % 1 != 0).any()
        or np.isinf(a[:, 3:]).any()
    ):
        raise ValueError(f"Invalid observation in {path}")
    return a


def segment(s):
    if 0 <= s < 80100:
        return 80100
    return 82800 if 81000 <= s < 82800 else 0


def jump(es, previous):
    return abs(es - previous) > 0.005 * previous


class Clock:
    """Advance once per second. Compressed replay may skip empty seconds.

    Idle time cannot form candles, confirm signals or create fills. Elapsed time
    checks at the next observation have the same result in either mode.
    """

    def __init__(self):
        from .m2_price import Engine

        self.factory = Engine
        self.engine = None
        self.now = self.seen = -1
        self.es = self.nq = None
        self.moved = -1
        self.resets = 0
        self.samples = 0

    def tick(self, s, quote=None):
        if s <= self.now or s < 0 or s >= 82800:
            raise ValueError("Clock must advance within a session")
        self.now = s
        if quote is None or not segment(s):
            return None
        es, nq, rty, vix = quote
        if (
            self.engine is None
            or s - self.seen > MAX_GAP
            or s - self.moved >= 180
            or jump(es, self.es)
            or jump(nq, self.nq)
            or segment(self.seen) != segment(s)
        ):
            self.engine = self.factory()
            self.resets += 1
            self.moved = s
        if es != self.es:
            self.moved = s
        self.seen, self.es, self.nq = s, es, nq
        self.samples += 1
        event = self.engine.update(s, es, nq, rty, vix)
        if event is None or s - self.moved >= 30 or segment(s) - s < 90:
            return None
        risk = round(USD * (es - event.stop) * event.side, 6)
        if not (0 < risk <= 60 and (event.target - es) * event.side > 0):
            return None
        row = asdict(event)
        row.update(s=s, mark=es, risk=risk)
        return row

    def status(self):
        if not segment(self.now):
            return "closed"
        if self.seen < 0 or self.now - self.seen > MAX_GAP:
            return "stale"
        if self.now - self.moved >= 30:
            return "unchanged"
        return self.engine.status()


@dataclass
class Attempt:
    """One submitted hypothetical action. Only new observations can change fills."""

    row: dict
    delay: int = 6
    entry_s: int = -1
    entry: float = 0
    due: int = -1
    stop_due: int = -1

    def __post_init__(self):
        self.limit = segment(self.row["s"])
        self.last_s = self.moved = self.row["s"]
        self.last = self.row["mark"]
        self.side = self.row["side"]

    def advance(self, s, price):
        if s <= self.last_s or not isfinite(price) or price <= 0:
            raise ValueError("Nonmonotone or invalid execution observation")
        if s >= self.limit:
            return self.finish()
        gap = s - self.last_s > MAX_GAP or jump(price, self.last)
        if s - self.moved >= 180:
            if price == self.last:
                return None
            gap = True
        if price != self.last:
            self.moved = s
        self.last_s, self.last = s, price
        if self.entry_s < 0:
            if gap:
                return {"reason": "cancel", "exit_s": s, "gross": 0.0, "cost": 0.0, "net": 0.0}
            if s < self.row["s"] + self.delay:
                return None
            self.entry_s = s
            self.entry = price
            self.due = min(s + self.row["horizon"], self.limit - 20)
            # A market order can gap through its own stop. Never credit a
            # target at the same timestamp as the entry.
            if (price - self.row["stop"]) * self.side <= 0:
                self.stop_due = s + self.delay // 2
            return None
        if gap:
            return self.exit(s, price, "gap")
        if self.stop_due >= 0:
            if s >= min(self.due, self.stop_due):
                return self.exit(s, price, "time" if self.due < self.stop_due else "stop")
            return None
        if s >= self.due:
            if self.row["target"] is not None and (price - self.row["target"]) * self.side >= 0.25:
                return self.exit(s, self.row["target"], "target")
            return self.exit(s, price, "time")
        if (price - self.row["stop"]) * self.side <= 0:
            self.stop_due = s + self.delay // 2
        elif self.row["target"] is not None and (price - self.row["target"]) * self.side >= 0.25:
            return self.exit(s, self.row["target"], "target")
        return None

    def finish(self):
        if self.entry_s < 0:
            return {"reason": "cancel", "exit_s": self.limit, "gross": 0.0, "cost": 0.0, "net": 0.0}
        return {
            "reason": "unresolved",
            "entry_s": self.entry_s,
            "entry": self.entry,
            "exit_s": self.limit,
        }

    def exit(self, s, price, reason):
        gross = (price - self.entry) * self.side * USD
        return dict(
            entry_s=self.entry_s,
            entry=self.entry,
            exit_s=s,
            exit=price,
            gross=gross,
            cost=COST,
            net=round(gross - COST, 2),
            reason=reason,
        )


@dataclass
class Limits:
    attempts: int = 0
    fills: int = 0
    released: int = 0
    net: float = 0.0
    locked: bool = False

    def allows(self, s):
        return (
            not self.locked
            and self.attempts < 5
            and self.fills < 3
            and self.net > -100
            and s >= self.released
        )

    def record(self, out):
        self.attempts += 1
        self.released = out["exit_s"] + 1
        if out["reason"] in ("gap", "unresolved"):
            self.locked = True
        if out["reason"] not in ("cancel", "unresolved"):
            self.fills += 1
            self.released = out["exit_s"] + 600
            self.net = round(self.net + out["net"], 2)


def path(row, t, p, i, delay=6):
    order = Attempt(row, delay)
    for j in range(i + 1, len(t)):
        result = order.advance(t[j], p[j])
        if result is not None:
            return result
    return order.finish()


def extract_day(args):
    folder, day = args
    meta = dict(date=day, observed=False, samples=0, resets=0, candidates=0, vix=False)
    file = Path(folder) / (day + ".npy")
    if not file.is_file():
        return meta, []
    a = read(file)
    clock = Clock()
    t = a[:, 0].astype(int).tolist()
    p = a[:, 1].tolist()
    rows = []
    for i, (s, es, nq, rty, vix) in enumerate(zip(t, p, *a[:, 2:].T.tolist())):
        event = clock.tick(s, (es, nq, rty, vix))
        if event is not None:
            event["date"] = day
            event.update(path(event, t, p, i))
            event["delayed"] = path(event, t, p, i, 12)
            rows.append(event)
    meta.update(
        observed=bool(clock.samples),
        samples=clock.samples,
        resets=clock.resets,
        candidates=len(rows),
        vix=bool(np.isfinite(a[:, 4]).any()),
    )
    return meta, rows
