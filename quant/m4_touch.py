"""ES reaction events. Only sampled interactions with previously published levels qualify."""

from __future__ import annotations

from math import isfinite
from statistics import median

from .m2_sim import MAX_GAP, jump, segment
from .m3_engine import Bar, Engine, edge, history, memory, relative, wick
from .m3_levels import TICK


def _name(key):
    return key.replace("prior_day_cash_", "prior_cash_")


def _approach(tape, i, born, z, atr):
    """Find a departure on the incoming side since this level became available."""
    s = tape[i][0]
    prev = tape[i - 1][1]
    if z.lo <= prev <= z.hi:
        return None
    d = 1 if prev < z.lo else -1
    near = edge(z, d)
    clearance = max(1.5, (2 if z.strength >= 4.5 else 2.5) * atr)
    for j in range(i - 1, born - 1, -1):
        t, p = tape[j][:2]
        gap = (near - p) * d
        if s - t > 360 or gap <= 0:
            break
        if gap >= clearance and s - t >= 12:
            return d, int(t), p, j
    return None


class _Visit:
    """Track one interaction with a frozen band, including a possible secondary reaction."""

    def __init__(self, s, i, z, zones, atr, bars, approach):
        self.d, self.origin, self.initial, self.departure = approach
        self.contact = i
        self.touch = self.last = s
        self.z, self.zones, self.atr = z, zones, atr
        self.bars = bars.copy()
        self.near, self.far = edge(z, self.d), edge(z, -self.d)
        self.threshold = max(0.5, 0.5 * atr)
        self.release = max(0.75, atr)
        self.peak, self.dwell = 0.0, 0
        self.inside = self.released = self.dead = False
        self.broken = self.returned = self.bottom = None
        self.sign = self.since = self.count = 0

    def observe(self, s, p):
        expiry = self.broken + 720 if self.broken is not None else self.touch + 240
        if s > expiry:
            self.dead = True
            return None
        d, z = self.d, self.z
        near, far = d * (p - self.near), d * (p - self.far)
        self.peak = max(self.peak, near)
        inside = near >= 0 >= far
        if inside and self.inside:
            self.dwell += s - self.last
        self.last, self.inside = s, inside

        # Only a sampled return to the frozen band after a genuine departure
        # can turn a second push through the far edge into a retest.
        if self.broken is not None:
            if far >= self.release:
                self.released = True
            if inside and self.released and self.returned is None:
                self.returned = s
                self.bottom = near
            if self.returned is not None:
                self.bottom = min(self.bottom, near)

        sign = 1 if far > 0 else -1 if near < 0 else 0
        if sign != self.sign:
            self.sign, self.since, self.count = sign, s, 0
        self.count += 1
        if not sign or self.count < 5 or s - self.since < 18:
            return None
        extension = far if sign > 0 else -near
        if extension < self.threshold:
            return None
        if sign > 0 and self.broken is not None and self.returned is None:
            return None
        if extension > max(1.5, 1.75 * self.atr):
            self.dead = True
            return None
        if sign < 0:
            self.dead = True
            # A quote at the near edge alone is insufficient to fade the level.
            if self.peak >= d * (z.price - self.near):
                return "reject"
            return None
        if self.broken is None:
            self.broken, self.released = s, far >= self.release
            return "break"
        self.dead = True
        return "retest"


def _leg(tape, j, i, side):
    """Directional efficiency and sampled volume split for an observed leg."""
    first = prev = tape[j][1]
    travel = volume = signed = 0.0
    valid = True
    for k in range(j + 1, i + 1):
        row = tape[k]
        change, qty = row[1] - prev, row[5]
        prev = row[1]
        travel += abs(change)
        if 0 <= qty < 50000:
            volume += qty
            signed += qty if change > 0 else -qty if change < 0 else 0
        else:
            valid = False
    efficiency = side * (prev - first) / max(TICK, travel)
    if not valid or not volume:
        return efficiency, 0.0, 0.0
    return efficiency, side * signed / volume, volume / (tape[i][0] - tape[j][0])


def _movement(x, tape, i, u, side):
    approach, impulse, before = _leg(tape, u.departure, u.contact, u.d)
    reaction, response, after = _leg(tape, u.contact, i, side)
    j = i
    while tape[j][0] > tape[i][0] - 30:
        j -= 1
    x.update(
        approach_eff=approach,
        reaction_eff=reaction,
        pressure_30=_leg(tape, j, i, side)[0],
        approach_vol=impulse,
        reaction_vol=response,
        approach_vol_known=int(before > 0),
        reaction_vol_known=int(after > 0),
        reaction_pace=relative(after, before) or 0,
    )


def _candles(x, clock, u, side):
    """Use completed candles for comparisons and only observed samples for the partial."""
    bars, b, atr = clock.bars, clock.bar, u.atr
    last = bars[-1]
    volumes = [v.volume for v in bars[-20:] if v.volume is not None]
    base = median(volumes) if len(volumes) >= 10 else 0
    fraction = ((clock.seen - int(clock.seconds)) % 60 + 1) / 60
    pace = relative(b.v if b.ok else None, base * max(0.15, fraction))
    vol = relative(last.volume, last.baseline)
    recent = bars[-5:]
    pairs = list(zip(bars[-6:-1], recent))
    travel = sum(abs(v.c - w.c) for v, w in pairs) + abs(b.c - last.c)
    x.update(
        partial_wick=wick(side, b.o, b.h, b.l, b.c),
        partial_body=side * (b.c - b.o) / atr,
        partial_range=(b.h - b.l) / atr,
        wick=wick(side, last.o, last.h, last.l, last.c),
        body=side * (last.c - last.o) / atr,
        candle_range=(last.h - last.l) / atr,
        close=side * (last.c - u.z.price) / atr,
        range5=(max(v.h for v in recent) - min(v.l for v in recent)) / atr,
        compression=sum(v.h - v.l for v in recent) / (5 * atr),
        efficiency=abs(b.c - bars[-6].c) / max(TICK, travel),
        occupancy=sum(u.z.lo <= v.c <= u.z.hi for v in recent) / 5,
        overlaps=sum(max(v.l, w.l) <= min(v.h, w.h) for v, w in pairs) / 5,
        vol_source=int(last.source == "bar"),
        vol_known=int(vol is not None),
        vol_relative=vol or 0,
        vol_partial_known=int(pace is not None),
        vol_pace=pace or 0,
        vol_pressure=sum(
            (v.volume or 0) * side * (v.c - v.o) / max(TICK, v.h - v.l) for v in recent
        )
        / max(1, sum(v.volume or 0 for v in recent)),
    )
    for n in (1, 5, 15):
        x["move_" + str(n)] = side * (b.c - bars[-n].c) / atr


def _offer(clock, tape, start, i, u, family):
    s, p = clock.seen, clock.es
    z, d, atr = u.z, u.d, u.atr
    side = -d if family == "reject" else d
    swing = None
    if family == "reject":
        swing = u.near + d * u.peak
    elif family == "retest":
        swing = u.near + d * u.bottom
    rivals = sorted(
        (v for v in u.zones if v != z and v.strength >= 4), key=lambda v: abs(v.price - p)
    )
    ahead = [v for v in rivals if (edge(v, side) - p) * side > 0]
    target = next((edge(v, side) for v in ahead if v.strength >= 5), None)
    room = abs(target - p) if target is not None else 0.0
    members = tuple((_name(name), price) for name, price in z.members)
    names = [k for k, _ in members]
    prior = history(u.bars, z, atr, clock.seconds)
    x = memory(prior, d, s, atr)
    x.update(
        side=side,
        direction=d,
        is_break=int(family == "break"),
        is_reject=int(family == "reject"),
        is_retest=int(family == "retest"),
        sweep=int(family == "reject" and u.peak > z.hi - z.lo and u.broken is None),
        failed_break=int(family == "reject" and u.broken is not None),
        cash=int(55800 <= s < 79200),
        minute=clock.bar.m,
        atr=atr,
        strength=z.strength,
        votes=z.families,
        members=len(z.members),
        has_ma=int(any(k.startswith(("sma_", "ema_")) for k in names)),
        prior_level=int(
            any(k.startswith(("prior_day_", "prior_cash_", "prior_week_")) for k in names)
        ),
        swing_level=int(any(k.startswith("swing_") for k in names)),
        opening_level=int(
            any(
                k.startswith(("cash_", "opening_", "initial_balance_", "overnight_"))
                and "vwap" not in k
                and "session" not in k
                for k in names
            )
        ),
        vwap_level=int(any("vwap" in k for k in names)),
        value_level=int(any(k.startswith("value_") for k in names)),
        wall_level=int(any(k.endswith("_wall") for k in names)),
        round_level=int(any(k.startswith("round_") for k in names)),
        band=(z.hi - z.lo) / atr,
        extension=side * (p - edge(z, -side)) / atr,
        rival_strength=ahead[0].strength if ahead else 0,
        rival_distance=abs(edge(ahead[0], side) - p) / atr if ahead else 0,
        in_rival=int(any(v.lo <= p <= v.hi for v in rivals)),
        has_room=int(target is not None),
        room=room,
        room_atr=room / atr,
        touch_age=s - u.touch,
        hold_age=s - u.since,
        break_age=s - u.broken if u.broken is not None else 0,
        retest_age=s - u.returned if u.returned is not None else 0,
        retest_depth=(z.hi - z.lo - u.bottom) / atr if u.bottom is not None else 0,
        approach_age=u.touch - u.origin,
        approach_speed=60 * d * (u.near - u.initial) / ((u.touch - u.origin) * atr),
        dwell=u.dwell,
        penetration=u.peak / atr,
        retreat=(u.peak - d * (p - u.near)) / atr,
    )
    _movement(x, tape, i, u, side)
    _candles(x, clock, u, side)
    return dict(
        i=i,
        s=s,
        start=start,
        mark=p,
        side=side,
        family=family,
        level=_name(z.primary),
        price=z.price,
        lo=z.lo,
        hi=z.hi,
        atr=atr,
        swing=swing,
        next_level=target,
        x=x,
        detail=dict(
            members=members,
            rivals=[(_name(v.primary), v.price, v.strength) for v in rivals[:4]],
            recent=prior,
            direction=d,
            approach_s=u.origin,
            approach_mark=u.initial,
            touch_s=u.touch,
            touch_mark=tape[u.contact][1],
            hold_s=u.since,
            break_s=u.broken,
            retest_s=u.returned,
        ),
    )


def events(a, bars, daily, walls, seconds=False):
    """Yield one decision at most per fresh observation, priced at the ES signal mark.

    a contains session second, ES, NQ, RTY, VIX and ES volume increment.
    Pass previously known daily levels, completed OHLCV by minute and published
    walls by five-minute cash slot. Bar-end observations are assigned to s-1
    with seconds=True, but always become actionable at s.
    """
    clock = Engine(seconds=seconds)
    # Let prior cash and full-session highs/lows share the extreme-price vote.
    daily = tuple((k.replace("prior_cash_", "prior_day_cash_"), p, w) for k, p, w in daily)
    tape = a.tolist()
    for i, (stamp, p, nq, rty, vix, volume) in enumerate(tape):
        if not clock.now < stamp < 82800 or stamp != int(stamp):
            raise ValueError("Clock must advance within one session")
        s = clock.now = int(stamp)
        limit = segment(s)
        if not limit:
            continue
        if not (isfinite(p) and p > 0 and p % TICK == 0):
            raise ValueError("Invalid ES observation")
        if (
            clock.bar is None
            or s - clock.seen > MAX_GAP
            or s - clock.moved >= 180
            or limit != segment(clock.seen)
            or jump(p, clock.es)
        ):
            clock.reset(s)
            start, known, watch, live, recent = i, {}, {}, [], []
        m = (s - int(seconds)) // 60
        if m != clock.bar.m:
            clock.complete(bars.get(m - 1))
            clock.bar = Bar(m)
            extra = daily
            wall = walls.get((s - 55800) // 300)
            if wall:
                extra = (*daily, ("call_wall", wall[0], 5), ("put_wall", wall[1], 5))
            zones = clock.map.zones(extra)
            previous, known, watch = known, {}, {}
            for z in zones:
                if z.strength < 4:
                    continue
                key = (z.primary, z.price)
                born = known[key] = previous.get(key, i)
                for tick in range(round(4 * z.lo), round(4 * z.hi) + 1):
                    watch[tick * TICK] = (z, born)
        changed = i == start or p != clock.es
        if changed:
            clock.moved = s
        clock.seen, clock.es, clock.nq, clock.rty, clock.vix = s, p, nq, rty, vix
        clock.bar.add(s, p, volume)
        if changed and p in watch:
            z, born = watch[p]
            atr = clock.map.atr
            recent = [(t, q, r) for t, q, r in recent if s - t <= 480]
            if not any(abs(z.price - q) <= r for t, q, r in recent) and not any(
                abs(z.price - u.z.price) <= max(1, u.atr) for u in live
            ):
                approach = _approach(tape, i, born, z, atr)
                if approach:
                    live.append(_Visit(s, i, z, zones, atr, clock.bars, approach))
        if not live:
            continue
        best = None
        for u in live:
            family = u.observe(s, p)
            if family and (best is None or u.z.strength > best[0].z.strength):
                best = u, family
        live = [u for u in live if not u.dead]
        if best and s - clock.moved < 30 and limit - s >= 90:
            u, family = best
            recent.append((s, u.z.price, max(1, u.atr)))
            yield _offer(clock, tape, start, i, *best)
