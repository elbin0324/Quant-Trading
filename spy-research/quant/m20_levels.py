"""Synthetic study of repeated visits to a frozen ES level. No orders or profitability."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from itertools import groupby
from operator import attrgetter

from .m20 import Packet


@dataclass(frozen=True, slots=True)
class Level:
    """One predeclared, dated formation. All distances and prices use integer ES ticks."""

    day: str
    id: str
    direction: int
    origin_s: int
    pivot_s: int
    confirm_s: int
    pivot: int
    height_ticks: int
    band_ticks: int
    expires_s: int

    @property
    def departure_ticks(self):
        return (self.height_ticks + 1) // 2

    def __post_init__(self):
        if (
            not isinstance(self.day, str)
            or date.fromisoformat(self.day).isoformat() != self.day
            or not isinstance(self.id, str)
            or not self.id.strip()
            or any(type(v) is not int for k, v in asdict(self).items() if k not in ("id", "day"))
            or self.direction not in (-1, 1)
            or not 0 < self.origin_s < self.pivot_s < self.confirm_s < self.expires_s < 82800
            or not self.pivot > self.height_ticks > 0
            or not 0 < self.band_ticks < self.departure_ticks
        ):
            raise ValueError("Expected a dated level, ordered clocks and nested tick widths")


def _pause(day, s):
    # Preserve the legacy maintenance break even for an invented tape.
    return day < "2021-06-28" and 80100 <= s < 81000


def _seconds(packets, through_s, quiet):
    tape = defaultdict(list)
    previous = -1
    wire = None
    for p in packets:
        if not isinstance(p, Packet) or type(p.s) is not int or not 1 <= p.s < 82800:
            raise ValueError("Expected packet session seconds")
        if p.s > through_s:
            break
        if (
            type(p.us) is not int
            or not 0 <= p.us < 1_000_000
            or p.received_us < previous
            or p.symbol not in ("ES", "MES")
        ):
            raise ValueError("Expected ordered receipt timestamps")
        previous = p.received_us
        if p.symbol == "ES":
            if (
                type(p.age) is not int
                or (wire is not None and p.s - p.age < wire)
                or any(type(v) is not int or v <= 0 for v in (p.price, p.size))
                or p.ask is not None
                or p.ask_size is not None
                or p.s in quiet
            ):
                raise ValueError("Invalid ES transaction, source order or quiet declaration")
            wire = p.s - p.age
            tape[p.s].append(p)
    return tape


def _formation(level, tape, quiet):
    """Verify synthetic lineage from closed seconds only, through confirmation inclusive."""
    d = level.direction
    for s in range(level.origin_s, level.confirm_s + 1):
        batch = tape.get(s, ())
        if _pause(level.day, s) or any(not p.fresh for p in batch):
            raise ValueError("Blind or interrupted formation")
        if not batch:
            if s in quiet and s not in (level.origin_s, level.pivot_s, level.confirm_s):
                continue
            raise ValueError("Missing formation evidence")
        if any(p.us == batch[-1].us and p.price != batch[-1].price for p in batch):
            raise ValueError("Ambiguous final receipt in level formation")
        diff = d * (batch[-1].price - level.pivot)
        if s < level.pivot_s:
            ok = diff < 0
        elif s == level.pivot_s:
            ok = diff == 0
        elif s == level.confirm_s:
            ok = diff <= -level.height_ticks
        else:
            ok = -level.height_ticks < diff <= 0
        if not ok:
            raise ValueError("Unsubstantiated pivot or first confirmation clock")


def _describe(episode, prints, level):
    """Only transactions received while the episode was observable, including departure."""
    prices = [p.price for p in prints]
    high, low = max(prices), min(prices)
    opening, close = prices[0], prices[-1]
    d = episode["approach"]
    through = max(d * (p - level.pivot) for p in prices)
    retreat = max(d * (level.pivot - p) for p in prices)
    episode.update(
        last_print_s=prints[-1].s,
        elapsed_us=prints[-1].received_us - prints[0].received_us,
        candle=dict(
            open=opening,
            high=high,
            low=low,
            close=close,
            upper_wick_ticks=high - max(opening, close),
            lower_wick_ticks=min(opening, close) - low,
            signed_body_ticks=d * (close - opening),
            volume=sum(p.size for p in prints),
            prints=len(prints),
            tied_receipts=len({p.received_us for p in prints}) < len(prints),
        ),
        through_ticks=max(0, through),
        retreat_ticks=max(0, retreat),
        crossed_and_closed_inside=through > 0 and d * (close - level.pivot) < 0,
    )


def _track(level, tape, through_s, quiet):
    _formation(level, tape, quiet)
    origin_side = -level.direction
    armed = origin_side
    observed_break = False
    active = None
    prints = []
    episodes, jumps = [], []
    status, terminal = "observing", None
    verified_quiet = 0
    for s in range(level.confirm_s + 1, min(level.expires_s, through_s) + 1):
        batch = tape.get(s, ())
        if _pause(level.day, s):
            status, terminal = "scheduled_break", s
            break
        if s in quiet:
            verified_quiet += 1
            continue
        if not batch or any(not p.fresh for p in batch):
            status, terminal = ("stale_packet" if batch else "absent_unverified"), s
            break
        for us, group in groupby(batch, key=attrgetter("us")):
            received = list(group)
            offsets = [p.price - level.pivot for p in received]
            low, high = min(offsets), max(offsets)
            band, departure = level.band_ticks, level.departure_ticks
            inside = any(abs(x) <= band for x in offsets)
            left, right = low <= -departure, high >= departure
            # With no wire sequence, reordering distinct prices in a tied receipt
            # may change the visit boundary, traded volume, OHLC or the next side.
            if low != high:
                status, terminal = "ambiguous_receipt", s
                break
            side = -1 if left else 1 if right else None
            if active is None:
                if armed is None:
                    armed = side
                    continue
                if not inside:
                    if all(armed * x < -band for x in offsets):
                        jumps.append(dict(s=s, us=us, approach=-armed, reason="jump_through"))
                        # A leap is not an observed band visit. Re-arm only once separated.
                        armed = side
                        observed_break = False
                    continue
                active = dict(
                    ordinal=len(episodes) + 1,
                    prior_completed=len(episodes),
                    approach=-armed,
                    arrival_s=s,
                    arrival_us=us,
                    departure_s=None,
                    departure_us=None,
                    departure_side=None,
                    outcome="pending",
                )
                episodes.append(active)
                prints = []
            prints.extend(received)
            if side is None:
                continue
            if armed == origin_side:
                outcome = "rejection" if side == armed else "break"
            elif observed_break:
                outcome = "hold" if side == armed else "failed_break"
            else:
                # The last transition to the far side skipped the entire band.
                outcome = "far_rejection" if side == armed else "far_cross"
            observed_break = outcome in ("break", "hold")
            active.update(departure_s=s, departure_us=us, departure_side=side, outcome=outcome)
            _describe(active, prints, level)
            active = None
            armed = side
        if terminal is not None:
            break
    if terminal is None and through_s >= level.expires_s:
        status, terminal = "expired", level.expires_s
    if active is not None:
        if terminal is not None:
            active["outcome"] = "unresolved"
        _describe(active, prints, level)
    return dict(
        **asdict(level),
        departure_ticks=level.departure_ticks,
        status=status,
        terminal_s=terminal,
        verified_quiet_seconds=verified_quiet,
        jumps=jumps,
        episodes=episodes,
    )


def study(
    day: str, packets: list[Packet], levels: list[Level], through_s: int, *, verified_quiet=()
):
    """Illustrate causal registration and repeated interactions on an invented single-day tape.

    through_s is the final completed boundary. A verified quiet second is an explicit
    synthetic input. An empty M4 interval cannot supply this proof.
    """
    quiet = frozenset(verified_quiet)
    if (
        not isinstance(day, str)
        or date.fromisoformat(day).isoformat() != day
        or type(through_s) is not int
        or not 1 <= through_s < 82800
        or any(type(s) is not int or not 1 <= s < 82800 for s in quiet)
        or any(w.day != day for w in levels)
        or len({w.id for w in levels}) != len(levels)
    ):
        raise ValueError("Expected one session, distinct level IDs and valid observation clocks")
    tape = _seconds(packets, through_s, quiet)
    rows = [
        _track(w, tape, through_s, quiet)
        for w in sorted(levels, key=attrgetter("confirm_s", "id"))
        if w.confirm_s <= through_s
    ]
    # Group by receipt, never by a later result. No price priority within a collision.
    arrivals = defaultdict(list)
    for row in rows:
        for episode in row["episodes"]:
            arrivals[episode["arrival_s"], episode["arrival_us"]].append((row, episode))
    for simultaneous in arrivals.values():
        for row, episode in simultaneous:
            episode["concurrent_ids"] = sorted(
                other["id"] for other, _ in simultaneous if other["id"] != row["id"]
            )
    return dict(
        evidence="Synthetic ES level interactions only. No orders or returns.",
        day=day,
        through_s=through_s,
        levels=rows,
    )


def example():
    """Two nearby resistance levels, failed visits, a break, a retest and a blind interval."""
    day = "2026-01-15"
    levels = [
        Level(day, "A", 1, 100, 101, 102, 24000, 12, 2, 111),
        Level(day, "B", 1, 102, 103, 104, 24002, 12, 2, 115),
    ]
    # (Tick offset from A, reported size). One list per second. B forms during A's first test.
    path = [
        [(-20, 3)],
        [(-7, 8), (0, 4)],
        [(-4, 2), (-12, 6)],
        [(-2, 3), (0, 6), (-1, 2), (2, 4)],
        [(1, 3), (-2, 1), (-4, 3), (-10, 8)],
        [(0, 2), (1, 1), (0, 4), (-1, 2), (1, 1), (0, 3)],
        [(-2, 2), (-1, 3), (-3, 1), (-7, 2)],
        [(1, 11), (0, 5), (-2, 7), (1, 12), (3, 8), (2, 6)],
        [(4, 14), (3, 6), (5, 4), (8, 17)],
        [(1, 4), (2, 1), (1, 2), (0, 5), (-1, 3), (1, 4)],
        [(4, 3), (3, 2), (5, 6), (8, 8)],
        [(1, 2), (0, 1), (2, 3)],
    ]
    packets = [
        Packet(100 + i, 125000 + j * 140000, 1, "ES", 24000 + p, size)
        for i, batch in enumerate(path)
        for j, (p, size) in enumerate(batch)
    ]
    return study(day, packets, levels, 112)
