"""Causal ES level encounters on sampled prices. See docs/m2-price.md."""

from collections import Counter
from dataclasses import dataclass
from math import ceil, isfinite, log, nan

TICK = 0.25
CASH = 930  # Minutes between the prior 18:00 and 09:30 in New York.
FEATURE_NAMES = (
    "side",
    "rejection",
    "failure",
    "retest",
    "major",
    "swing",
    "confluence",
    "cash_hours",
    "cash_open",
    "log_volatility",
    "risk_atr",
    "reward_risk",
    "minor_room",
    "age",
    "penetration",
    "outside_share",
    "accepted",
    "extension",
    "body",
    "wick",
    "location",
    "candle_range",
    "trend_2",
    "trend_20",
    "mean_distance",
    "efficiency",
    "compression",
    "activity",
    "path_efficiency",
    "impulse",
    "trigger_delay",
    "nq_move",
    "nq_stale",
    "rty_move",
    "rty_stale",
    "vix_move",
    "vix_stale",
)


@dataclass(frozen=True, slots=True)
class Setup:
    s: int
    side: int
    kind: str
    source: str
    level: float
    stop: float
    target: float
    horizon: int
    features: dict[str, float]


@dataclass(slots=True)
class _Bar:
    m: int
    o: float
    h: float
    low: float
    c: float
    samples: list[float]
    tr: float = 0.0
    changes: int = 0
    travel: float = 0.0
    nq: float = nan
    rty: float = nan
    vix: float = nan


@dataclass(slots=True)
class _Episode:
    start: int
    source: str
    level: float
    defense: int  # +1 on approach from above, -1 from below.
    atr: float
    band: float
    major: tuple[float, ...]
    minor: tuple[float, ...]
    extreme: float
    outside: int = 0
    observations: int = 0
    breached: bool = False
    consecutive: int = 0
    accepted: bool = False


@dataclass(slots=True)
class _Arm:
    episode: _Episode
    kind: str
    side: int
    trigger: float
    floor: float  # Minimum oriented price, including the frozen level.
    first: int = -1
    first_price: float = nan


def _clip(value: float) -> float:
    return max(-6.0, min(value, 6.0))


def _peer(current: float, previous: float, scale: float) -> tuple[float, float]:
    if current > 0 and previous > 0 and isfinite(current) and isfinite(previous):
        return _clip((current / previous - 1) * scale), 0.0
    return 0.0, 1.0


class Engine:
    """Consume increasing ES snapshots within one uninterrupted session segment.

    The caller owns the trading calendar. New segments start with an empty
    engine. Passing a gap above ten seconds also discards all price memory.
    """

    def __init__(self):
        self.counts = Counter()
        self._reset()

    def _reset(self):
        self._s = -1
        self._bar = None
        self._bars: list[_Bar] = []
        self._episode: _Episode | None = None
        self._arm: _Arm | None = None
        self._eligible = 0
        self._first_minute = 0
        self._overnight_high = -1.0
        self._overnight_low = float("inf")
        self._major: dict[str, float] = {}
        self._swings: dict[str, tuple[int, float]] = {}
        self._nq = self._rty = self._vix = nan
        self._nq_time = self._rty_time = self._vix_time = -999

    def status(self) -> str:
        """Small, read-only status for a monitoring clock, including idle seconds."""
        if self._bar is None:
            return "Waiting for the first observed price"
        if len(self._bars) < 20:
            return f"Collecting candles ({len(self._bars)}/20)"
        if a := self._arm:
            action = "above" if a.side == 1 else "below"
            verb = "Confirming" if a.first >= 0 else "Armed"
            return f"{verb} {a.kind} {action} {a.trigger:.2f} at {a.episode.source}"
        if e := self._episode:
            state = "Accepted break" if e.accepted else "Testing"
            return f"{state} at {e.source} {e.level:.2f}"
        if self._bar.m < self._eligible:
            return "Waiting for a new level test"
        return "Watching support and resistance"

    def update(self, s: int, es: float, nq: float, rty: float, vix: float) -> Setup | None:
        """Use an actual observation, never an interpolated heartbeat.

        s counts whole seconds since the prior 18:00 Eastern. Inputs are
        prices in points. Missing RTY and VIX are represented by NaN.
        """
        if not self._s < s < 82_800 or s != int(s):
            raise ValueError("Expected increasing integer session seconds in [0, 82800)")
        s, es = int(s), float(es)
        if not (es > 0 and isfinite(es)) or es % TICK:
            raise ValueError("Expected a positive quarter-point ES price")
        if self._s >= 0 and s - self._s > 10:
            self.counts["gap"] += 1
            self._reset()
        m = s // 60
        b = self._bar
        if b is None or b.m != m:
            # Close the preceding candle before the new mark can affect
            # its level test, peer prices, wick, high or low.
            if b is None:
                self._first_minute = m + int(s % 60 > 9)
            elif b.m >= self._first_minute:
                self._finish(b)
            self._bar = _Bar(m, es, es, es, es, [es])
        else:
            b.samples.append(es)
            if es != b.c:
                b.changes += 1
                b.travel += abs(es - b.c)
                b.c = es
                if es > b.h:
                    b.h = es
                elif es < b.low:
                    b.low = es

        # A repeated value cannot tell us whether the source was updating.
        # After missing data require a new observed change to restore a peer.
        if nq != self._nq:
            self._nq_time = s if nq > 0 and self._nq > 0 else -999
            self._nq = nq
        if rty != self._rty:
            self._rty_time = s if rty > 0 and self._rty > 0 else -999
            self._rty = rty
        if vix != self._vix:
            self._vix_time = s if vix > 0 and self._vix > 0 else -999
            self._vix = vix
        gap = s - self._s
        self._s = s
        if self._arm:
            return self._confirm(es, gap)
        return None

    def _finish(self, b: _Bar):
        end = (b.m + 1) * 60
        if end - self._nq_time <= 30:
            b.nq = float(self._nq)
        if end - self._rty_time <= 30:
            b.rty = float(self._rty)
        if end - self._vix_time <= 60:
            b.vix = float(self._vix)
        bars = self._bars
        prev = bars[-1].c if bars else b.o
        b.tr = max(b.h, prev) - min(b.low, prev)
        if self._arm:
            # The entire next candle was reserved for intraminute confirmation.
            self.counts["arm_expired"] += 1
            self._arm = None
        elif len(bars) >= 20 and b.m >= self._eligible:
            if self._episode is None:
                self._episode = self._touch(b, prev)
            if self._episode:
                self._advance(b, prev, self._episode)

        # This bar can contribute to a level only after testing the old ones.
        bars.append(b)
        if len(bars) > 20:
            bars.pop(0)
        if len(bars) >= 5:
            left, near, mid, right, last = bars[-5:]
            if mid.h >= max(left.h, near.h) and mid.h > max(right.h, last.h):
                self._swings["swing_high"] = (mid.m, mid.h)
            if mid.low <= min(left.low, near.low) and mid.low < min(right.low, last.low):
                self._swings["swing_low"] = (mid.m, mid.low)
        # Ignore the opening minute of the evening. The first capture may
        # still carry a price from before the maintenance break.
        if 1 <= b.m < CASH and self._first_minute <= 1:
            self._overnight_high = max(self._overnight_high, b.h)
            self._overnight_low = min(self._overnight_low, b.low)
            if b.m == CASH - 1:
                self._major["overnight_high"] = self._overnight_high
                self._major["overnight_low"] = self._overnight_low
        if b.m in (15, CASH + 14) and len(bars) >= 15:
            name = "opening" if b.m == 15 else "cash"
            self._major[name + "_high"] = max(x.h for x in bars[-15:])
            self._major[name + "_low"] = min(x.low for x in bars[-15:])

    def _touch(self, b: _Bar, prev: float) -> _Episode | None:
        bars = self._bars
        ranges = [x.tr for x in bars]
        atr = max(0.5, (sum(ranges) - max(ranges) - min(ranges)) / 18)
        band = TICK * max(1, round(0.2 * atr / TICK))
        minor = {
            "range_high": max(x.h for x in bars),
            "range_low": min(x.low for x in bars),
        }
        for name, (minute, price) in self._swings.items():
            if b.m - minute <= 45:
                minor[name] = price
        # A candle that tests both directions gives no unique approach.
        # Keep one event per contact, prioritizing fixed references.
        selected = None
        for bucket in (self._major, minor):
            for source, level in bucket.items():
                distance = prev - level
                if distance >= band and b.low <= level:
                    side = 1
                elif distance <= -band and b.h >= level:
                    side = -1
                else:
                    continue
                if selected and selected[0] != side:
                    self.counts["conflict"] += 1
                    return None
                rank = (bucket is minor, abs(distance))
                if selected is None or rank < selected[1]:
                    selected = side, rank, source, level
        if selected is None:
            return None
        side, _, source, level = selected
        self.counts["contact"] += 1
        return _Episode(
            b.m,
            source,
            level,
            side,
            atr,
            band,
            tuple(self._major.values()),
            tuple(minor.values()),
            level,
        )

    def _advance(self, b: _Bar, prev: float, e: _Episode):
        d, z, w = e.defense, e.level, e.band
        adverse, favorable = (b.low, b.h) if d == 1 else (b.h, b.low)
        if d * (adverse - e.extreme) < 0:
            e.extreme = adverse
        e.observations += len(b.samples)
        e.outside += sum(d * (p - z) <= -w for p in b.samples)
        close = d * (b.c - z)
        if close >= w:
            kind = "failure" if e.breached else "rejection"
            side, floor = d, d * e.extreme
        elif (
            e.accepted and close <= -w and d * (favorable - z) >= -w and d * (favorable - prev) > 0
        ):
            # The excursion that established the break is not a retest.
            kind, side = "retest", -d
            floor = min(side * z, side * favorable)
        else:
            if close <= -w:
                e.breached = True
                e.consecutive += 1
                if e.consecutive == 2 and not e.accepted:
                    e.accepted = True
                    self.counts["accepted"] += 1
            else:
                e.consecutive = 0
            if b.m - e.start >= 7:
                self._episode = None
                self.counts["episode_expired"] += 1
            return
        trigger = b.h + TICK if side == 1 else b.low - TICK
        self._arm = _Arm(e, kind, side, trigger, floor)
        self._episode = None
        self.counts["armed_" + kind] += 1

    def _confirm(self, p: float, gap: int) -> Setup | None:
        a = self._arm
        e, side = a.episode, a.side
        s = self._s
        if gap > 6 or side * (p - e.level) <= -e.band:
            self._arm = None
            self._eligible = s // 60 + 1
            self.counts["invalidated"] += 1
            return None
        a.floor = min(a.floor, side * p)
        if side * (p - a.trigger) < 0:
            a.first = -1
            return None
        if a.first < 0:
            a.first = s
            a.first_price = p
            return None
        # An unchanged screen is not a second move. Require a new tick
        # beyond both the first crossing and the immediately previous mark.
        if (
            s - a.first < 3
            or side * (p - a.first_price) < TICK
            or side * (p - self._bar.samples[-2]) < TICK
        ):
            return None

        self._arm = None
        self._eligible = s // 60 + 1
        pad = TICK * ceil(0.2 * e.atr / TICK)
        risk = max(1.5, side * p - a.floor + pad)
        if risk > max(2.0, 3 * e.atr):
            self.counts["extended"] += 1
            return None
        room = min(
            (side * (z - p) for z in e.major if side * (z - p) > 0 and abs(z - e.level) > e.band),
            default=float("inf"),
        )
        reward = min(2 * risk, room - TICK)
        if reward < 1.2 * risk:
            self.counts["room"] += 1
            return None
        horizon = 60 * min(30, max(8, round(8 * (risk / e.atr) ** 2)))
        features = self._features(a, p, risk, reward)
        self._eligible = s // 60 + 3
        self.counts["setups"] += 1
        return Setup(
            s,
            side,
            a.kind,
            e.source,
            e.level,
            p - side * risk,
            p + side * reward,
            horizon,
            features,
        )

    def _features(self, a: _Arm, p: float, risk: float, reward: float) -> dict[str, float]:
        side, e, bars = a.side, a.episode, self._bars
        scale = e.atr
        b = bars[-1]
        span = max(TICK, b.h - b.low)
        wick = (min(b.o, b.c) - b.low) - (b.h - max(b.o, b.c))
        recent = bars[-5:]
        mean = sum((x.h + x.low + x.c) / 3 for x in bars) / 20
        travel = sum(abs(x.c - y.c) for x, y in zip(bars, bars[1:])) + abs(p - b.c)
        ratio = (sum(x.tr for x in recent) / 5 + TICK) / (sum(x.tr for x in bars[:-5]) / 15 + TICK)
        transitions = sum(len(x.samples) - 1 for x in recent)
        total_path = sum(x.travel for x in recent)
        movement = sum(x.c - x.o for x in recent)
        minor_room = min(
            (side * (z - p) for z in e.minor if side * (z - p) > 0 and abs(z - e.level) > e.band),
            default=3 * risk,
        )
        neighbors = sum(abs(z - e.level) <= e.band for z in e.major + e.minor) - 1
        s = self._s
        nq, nq_stale = _peer(
            self._nq if s - self._nq_time <= 30 else nan, bars[-2].nq, side * p / scale
        )
        rty, rty_stale = _peer(
            self._rty if s - self._rty_time <= 30 else nan, bars[-2].rty, side * p / scale
        )
        vix, vix_stale = _peer(
            self._vix if s - self._vix_time <= 60 else nan, bars[-2].vix, -side * 100
        )
        values = (
            side,
            a.kind == "rejection",
            a.kind == "failure",
            a.kind == "retest",
            e.source.startswith(("opening_", "cash_", "overnight_")),
            e.source.startswith("swing_"),
            min(3, neighbors),
            CASH <= s // 60 < CASH + 390,
            CASH <= s // 60 < CASH + 60,
            log(scale / TICK),
            risk / scale,
            reward / risk,
            min(3.0, minor_room / risk),
            (b.m - e.start + 1) / 8,
            _clip(e.defense * (e.level - e.extreme) / scale),
            e.outside / e.observations,
            e.accepted,
            side * (p - e.level) / scale,
            side * (b.c - b.o) / span,
            side * wick / span,
            side * (2 * b.c - b.h - b.low) / span,
            _clip(b.tr / scale),
            _clip(side * (p - bars[-2].c) / scale),
            _clip(side * (p - bars[0].c) / scale),
            _clip(side * (p - mean) / scale),
            side * (p - bars[0].c) / max(TICK, travel),
            _clip(log(ratio)),
            sum(x.changes for x in recent) / max(1, transitions),
            side * movement / max(TICK, total_path),
            _clip(side * (p - b.c) / scale),
            s % 60 / 60,
            nq,
            nq_stale,
            rty,
            rty_stale,
            vix,
            vix_stale,
        )
        return dict(zip(FEATURE_NAMES, map(float, values), strict=True))
