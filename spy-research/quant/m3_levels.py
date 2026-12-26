"""Model 3 ES reference prices known at the close of a minute. See docs/m3-levels.md."""

from bisect import bisect_right
from dataclasses import dataclass
from math import isfinite, nan

TICK = 0.25
CASH = 930  # Minutes after 18:00 Eastern on the preceding calendar day.
CLOSE = CASH + 390

# Votes, not probabilities. Derived views of a price extreme and the entire
# moving-average ribbon each contribute only one family to a price zone.
EXTREME, OPEN, VWAP, ROUND, AVERAGE, EXTERNAL = 1, 2, 4, 8, 16, 32
PERIODS = (200, 100, 50, 21, 20, 9)


def _tick(p):
    return round(4 * p) * TICK


@dataclass(frozen=True, slots=True)
class Zone:
    primary: str
    price: float
    lo: float
    hi: float
    members: tuple[tuple[str, float], ...]
    strength: float
    families: int = 1

    def explain(self) -> str:
        """Human-readable reason for the selected reference, independent of the outcome."""
        base = self.strength - 0.5 * min(self.families - 1, 3)
        lead = self.primary.replace("_", " ")
        if len(self.members) == 1:
            return f"{lead} at {self.price:.2f} stands alone with weight {base:g}."
        return (
            f"{lead} at {self.price:.2f} ranks first by weight ({base:g}) and source priority. "
            f"{len(self.members)} references across {self.families} "
            f"{'families' if self.families > 1 else 'family'} give a score of {self.strength:g}."
        )


def _cluster(refs, w):
    """Take priority first. Weak references cannot bridge, split or move a stronger zone."""
    # Each record is (base weight, tie priority, name, price, family). The
    # displayed price is an observed or rounded reference, never an average
    # of the levels that happen to be close together.
    starts, zones = [], []
    refs.sort(reverse=True)
    for weight, _, name, p, family in refs:
        i = bisect_right(starts, p)
        if i and p <= zones[i - 1][0]:
            row = zones[i - 1]
            row[2] |= family
            row[3].append((name, p))
            continue
        lo, hi = p - w, p + w
        if i and lo <= zones[i - 1][0]:
            lo = zones[i - 1][0] + TICK
        if i < len(starts) and hi >= starts[i]:
            hi = starts[i] - TICK
        starts.insert(i, lo)
        zones.insert(i, [hi, weight, family, [(name, p)]])
    out = []
    for lo, (hi, weight, mask, members) in zip(starts, zones):
        name, p = members[0]
        votes = mask.bit_count()
        score = weight + 0.5 * min(votes - 1, 3)
        out.append(Zone(name, p, lo, hi, tuple(members), score, votes))
    return out


class _Averages:
    """Compute on complete aligned bars only. The first EMA is seeded with the matching SMA."""

    def __init__(self, minutes):
        self.specs = []
        self.sums = [0.0]
        self.ema = {}
        self.refs = []
        for n in PERIODS:
            horizon = minutes * n
            if horizon > 1380:
                continue
            priority = minutes * 1000 + n * 2
            weight = 2 if horizon >= 200 else 1.5 if horizon >= 50 else 1
            suffix = f"_{n}_{minutes}m"
            self.specs.append((n, 2 / (n + 1), weight, priority, "ema" + suffix, "sma" + suffix))

    def push(self, c):
        sums, ema, refs = self.sums, self.ema, self.refs
        count = len(sums)
        sums.append(sums[-1] + c)
        refs.clear()
        for n, alpha, weight, priority, ename, sname in self.specs:
            if count < n:
                continue
            mean = (sums[-1] - sums[-1 - n]) / n
            x = mean if count == n else ema[n] + alpha * (c - ema[n])
            ema[n] = x
            refs.append((weight, priority + 1, ename, _tick(x), AVERAGE))
            refs.append((weight, priority, sname, _tick(mean), AVERAGE))


class Levels:
    """One uninterrupted session segment. Replace the instance at a gap or scheduled break."""

    def __init__(self):
        self.atr = 0.5
        self.band = TICK
        self._m = self._start = -1
        self._c = None
        self._h, self._l, self._tr = [], [], []
        self._h5, self._l5 = [], []
        self._frames = [(n, _Averages(n)) for n in (1, 5, 15, 60)]
        self._swings = {}
        self._fixed = []
        self._hour = []
        self._sh = self._ch = 0.0
        self._sl = self._cl = float("inf")
        self._sv = self._cv = self._spv = self._cpv = 0.0
        self._cache = None

    def _pivots(self, high, low, hname, lname, life, weight):
        if len(high) < 5:
            return
        expires = self._m + life
        h, low_p = high[-3], low[-3]
        if h >= high[-5] and h >= high[-4] and h > high[-2] and h > high[-1]:
            self._swings[hname] = (expires, (weight, 4, hname, h, EXTREME))
        if low_p <= low[-5] and low_p <= low[-4] and low_p < low[-2] and low_p < low[-1]:
            self._swings[lname] = (expires, (weight, 4, lname, low_p, EXTREME))

    def push(self, m, o, h, l, c, volume=None):  # noqa: E741 - standard OHLC arguments
        """Append one completed minute of ES OHLC and optional contracts traded in that minute."""
        if not 0 <= m < 1380 or m != int(m) or (self._m >= 0 and m != self._m + 1):
            raise ValueError("Expected consecutive completed session minutes")
        if not (0 < l <= o <= h and l <= c <= h and isfinite(h)) or (
            o % TICK or h % TICK or l % TICK or c % TICK
        ):
            raise ValueError("Expected a valid ES candle on the quarter-point grid")
        self._m, self._cache = m, None
        if self._start < 0:
            self._start = m
        first = self._start
        prev = self._c if self._c is not None else o
        self._c = c
        high, low, tr = self._h, self._l, self._tr
        high.append(h)
        low.append(l)
        tr.append(max(h, prev) - min(l, prev))
        if len(tr) >= 20:
            recent = tr[-20:]
            self.atr = max(0.5, (sum(recent) - min(recent) - max(recent)) / 18)
            self.band = max(TICK, _tick(0.2 * self.atr))

        # Full-window anchors must have been observed from their start. Ignore
        # minute zero here because a screen can still carry the prior close.
        v = volume if volume is not None and isfinite(volume) and volume >= 0 else nan
        pv = (h + l + c) / 3 * v
        if first <= 1 <= m:
            self._sh, self._sl = max(self._sh, h), min(self._sl, l)
            self._sv += v
            self._spv += pv
            if m == 1:
                self._fixed.append((3, 2, "evening_open", o, OPEN))
            elif m == 15:
                self._fixed.extend(
                    [
                        (5, 8, "opening_high", self._sh, EXTREME),
                        (5, 8, "opening_low", self._sl, EXTREME),
                    ]
                )
            elif m == CASH - 1:
                self._fixed.extend(
                    [
                        (5, 9, "overnight_high", self._sh, EXTREME),
                        (5, 9, "overnight_low", self._sl, EXTREME),
                    ]
                )
        if first <= CASH <= m < CLOSE:
            self._ch, self._cl = max(self._ch, h), min(self._cl, l)
            self._cv += v
            self._cpv += pv
            if m == CASH:
                self._fixed.append((3, 7, "cash_open", o, OPEN))
            elif m == CASH + 14:
                self._fixed.extend(
                    [
                        (5, 10, "cash_high", self._ch, EXTREME),
                        (5, 10, "cash_low", self._cl, EXTREME),
                    ]
                )
            elif m == CASH + 59:
                self._fixed.extend(
                    [
                        (4, 8, "initial_balance_high", self._ch, EXTREME),
                        (4, 8, "initial_balance_low", self._cl, EXTREME),
                    ]
                )

        self._pivots(high, low, "swing_high", "swing_low", 45, 3)
        for n, frame in self._frames:
            if (m + 1) % n == 0 and len(high) >= n:
                frame.push(c)
                if n == 5:
                    self._h5.append(max(high[-5:]))
                    self._l5.append(min(low[-5:]))
                    self._pivots(self._h5, self._l5, "swing_5m_high", "swing_5m_low", 180, 4)
                elif n == 60:
                    self._hour = [
                        (4, 3, "prior_hour_high", max(high[-60:]), EXTREME),
                        (4, 3, "prior_hour_low", min(low[-60:]), EXTREME),
                    ]

    def zones(self, extra=()) -> list[Zone]:
        """Map after the last closed bar, sorted by price. Extras are (name, price, weight)."""
        if len(self._tr) < 20:
            return []
        if not extra and self._cache is not None:
            return self._cache.copy()
        refs = self._fixed + self._hour
        if self._sh:
            refs.append((4, 10, "session_high", self._sh, EXTREME))
            refs.append((4, 10, "session_low", self._sl, EXTREME))
        if self._ch:
            refs.append((4, 9, "cash_session_high", self._ch, EXTREME))
            refs.append((4, 9, "cash_session_low", self._cl, EXTREME))
        if self._sv > 0:
            refs.append((4, 5, "session_vwap", _tick(self._spv / self._sv), VWAP))
        if self._cv > 0:
            refs.append((4, 6, "cash_vwap", _tick(self._cpv / self._cv), VWAP))
        refs.append((3, 3, "range_high", max(self._h[-20:]), EXTREME))
        refs.append((3, 3, "range_low", min(self._l[-20:]), EXTREME))
        if len(self._h) >= 60:
            refs.append((4, 2, "range_60_high", max(self._h[-60:]), EXTREME))
            refs.append((4, 2, "range_60_low", min(self._l[-60:]), EXTREME))
        for expiry, ref in self._swings.values():
            if self._m <= expiry:
                refs.append(ref)
        center = int(self._c // 25)
        for i in range(max(1, center - 1), center + 3):
            unit = 100 if i % 4 == 0 else 50 if i % 2 == 0 else 25
            weight = 3 if unit == 100 else 2.5 if unit == 50 else 2
            refs.append((weight, 100000, f"round_{unit}", float(i * 25), ROUND))
        for _, frame in self._frames:
            refs.extend(frame.refs)
        for name, p, weight in extra:
            if (
                not isinstance(name, str)
                or not name.strip()
                or not (isfinite(p) and p >= TICK and isfinite(weight) and weight > 0)
            ):
                raise ValueError("Expected a named external level with positive price and weight")
            if name.startswith(("sma_", "ema_")):
                family, priority = AVERAGE, 0
            elif name.startswith(("prior_day_", "prior_week_")):
                family, priority = EXTREME, 7
            else:
                family, priority = EXTERNAL, 100001
            refs.append((weight, priority, name, _tick(p), family))
        out = _cluster(refs, self.band)
        if not extra:
            self._cache = out.copy()
        return out
