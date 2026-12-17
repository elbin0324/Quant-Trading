"""Causal ES clock, price-zone visit reconstruction and candidate generation.

The only inputs to tick are current observations, already published reference
levels and the preceding completed minute. No path or payoff appears here.
"""

from __future__ import annotations

from collections import Counter
from math import isfinite, log1p
from statistics import median

from .m2_sim import MAX_GAP, jump, segment
from .m3_exits import FAMILIES, plans
from .m3_levels import Levels


def edge(z, d):
    return z.lo if d > 0 else z.hi


def wick(d, o, h, low, c):
    w = h - max(o, c) if d > 0 else min(o, c) - low
    return w / max(0.25, h - low)


def relative(a, b):
    return min(20, a / b) if a is not None and b else None


class Bar:
    def __init__(self, m):
        self.m = m
        self.samples = []
        self.v = 0
        self.h = self.l = None
        self.ok = True

    def add(self, s, price, volume):
        if not self.samples:
            self.o = self.h = self.l = price
        if not (0 <= volume < 50000):
            self.ok = False
        else:
            self.v += volume
        if price > self.h:
            self.h = price
        if price < self.l:
            self.l = price
        self.c = price
        self.samples.append((s, price, self.v if self.ok else None))


def history(bars, z, atr, seconds=False):
    """Reconstruct earlier independent interactions with today's frozen prices.

    No claim that a moving reference was at this price when the past test
    occurred. A probe must finish two more complete bars before it can count.
    """
    results = []
    armed = 0
    cool = 0
    for j, b in enumerate(bars[:-2]):
        if j < cool:
            continue
        if armed and (b.h >= z.lo if armed > 0 else b.l <= z.hi):
            d = armed
            hit = next(
                (i for i, (_, p, _) in enumerate(b.samples) if (p - edge(z, d)) * d >= 0), None
            )
            if hit is not None:
                second = b.samples[hit][0]
                seq = b.samples[hit:] + bars[j + 1].samples + bars[j + 2].samples
                peak = -1e8
                away = dwell = 0
                first_back = None
                prev = second
                for t, p, _ in seq:
                    dist = (p - z.price) * d
                    if z.lo <= p <= z.hi:
                        dwell += t - prev
                    prev = t
                    peak = max(peak, dist)
                    away = max(away, peak - dist)
                    if first_back is None and (p - edge(z, d)) * d <= -0.25 * atr:
                        first_back = t - second
                k = hit
                while k > 0 and second - b.samples[k][0] < 15:
                    k -= 1
                ref = b.samples[k][1]
                if j and second - b.samples[k][0] < 15:
                    ref = next(
                        (p for t, p, _ in reversed(bars[j - 1].samples) if second - t >= 15), ref
                    )
                results.append(
                    dict(
                        s=second,
                        direction=d,
                        touched=True,
                        dwell=dwell,
                        penetration=peak + (z.price - edge(z, d)) * d,
                        away=away,
                        wick=wick(d, b.o, b.h, b.l, b.c),
                        body=d * (b.c - b.o),
                        close=(b.c - z.price) * d,
                        velocity=d * (seq[0][1] - ref),
                        volume=relative(b.volume, b.baseline),
                        pace=relative(
                            seq[0][2],
                            (b.baseline or 0) * max(0.15, ((second - int(seconds)) % 60 + 1) / 60),
                        ),
                        vix=b.vix,
                        back=first_back,
                        range=b.h - b.l,
                        final=(bars[j + 2].c - z.price) * d,
                        source=b.source,
                    )
                )
                armed = 0
                cool = j + 3
                continue
        if b.c <= z.lo - atr:
            armed = 1
        elif b.c >= z.hi + atr:
            armed = -1
    return results


def memory(prior, d, s, a):
    x = dict(
        mem_count=len(prior),
        mem_same=0,
        mem_latest_same=0,
        mem_age=0,
        mem_decay=0,
        mem_vol_change=0,
        mem_recovery_rate=0,
        mem_return=0,
        mem_vol_seen=0,
        mem_speed=0,
        mem_vix=0,
        mem_vol_pace=0,
    )
    x.update(
        {
            "mem_" + key: 0
            for key in (
                "wick",
                "body",
                "velocity",
                "close",
                "penetration",
                "away",
                "dwell",
                "range",
                "final",
                "vol_ratio",
                "mean_away",
                "mean_wick",
                "vol_mean",
            )
        }
    )
    if prior:
        recent = prior[-1]
        for key in ("body", "velocity", "close", "penetration", "away", "range", "final"):
            x["mem_" + key] = recent[key] / a
        volumes = [v["volume"] for v in prior if v["volume"] is not None]
        x.update(
            mem_same=sum(v["direction"] == d for v in prior),
            mem_latest_same=int(recent["direction"] == d),
            mem_age=s - recent["s"],
            mem_decay=(recent["away"] - prior[0]["away"]) / a,
            mem_recovery_rate=sum(v["back"] is not None for v in prior) / len(prior),
            mem_return=int(recent["back"] is not None),
            mem_speed=recent["back"] or 0,
            mem_wick=recent["wick"],
            mem_dwell=recent["dwell"],
            mem_vix=recent["vix"] or 0,
            mem_vol_seen=int(recent["volume"] is not None),
            mem_vol_ratio=recent["volume"] or 0,
            mem_vol_pace=recent["pace"] or 0,
            mem_vol_change=volumes[-1] - volumes[0] if volumes else 0,
            mem_mean_away=sum(v["away"] for v in prior) / len(prior) / a,
            mem_mean_wick=sum(v["wick"] for v in prior) / len(prior),
            mem_vol_mean=sum(volumes) / len(volumes) if volumes else 0,
        )
    return x


def focus(zones, p, d, atr):
    """Don't jump over a material barrier. Allow a stronger zone to win a close tie."""
    candidates = []
    for z in zones:
        distance = d * (edge(z, d) - p)
        if 0 < distance <= max(3, min(15, 3 * atr)) and z.strength >= 2:
            candidates.append((distance, z))
    if not candidates:
        return None
    block = min((dist for dist, z in candidates if z.strength >= 3), default=1e4)
    # A stronger but farther barrier cannot displace a closer structural one.
    return max(
        (z for dist, z in candidates if dist <= block),
        key=lambda z: (
            z.strength - 0.7 * d * (edge(z, d) - p) / atr,
            z.strength,
            -abs(z.price - p),
        ),
    )


class Setup:
    def __init__(self, s, d, z, a, zones, bars, seconds=False):
        self.start = s
        self.d = d
        self.z = z
        self.a = a
        self.zones = zones
        self.prior = history(bars, z, a, seconds)
        self.used = set()
        self.touched = self.beyond = self.broken = self.retest = None
        self.peak = self.bottom = None
        self.dwell = 0
        self.prev = s
        self.dead = False

    def observe(self, s, p):
        d, z, a = self.d, self.z, self.a
        dist = (p - edge(z, d)) * d
        far = (p - edge(z, -d)) * d
        action = None
        if self.touched is None:
            if s - self.start > 180 or dist < -max(5, 4 * a):
                self.dead = True
                return None
            if dist >= 0:
                self.touched = s
                self.peak = dist
            elif dist >= -max(0.5, 0.6 * a):
                action = "anticipate"
            elif s == self.start:
                action = "magnet"
        if self.touched is not None:
            if s - self.touched > 240:
                self.dead = True
                return None
            if z.lo <= p <= z.hi and s != self.touched:
                self.dwell += s - self.prev
            self.peak = max(dist, self.peak)
            if self.broken is None:
                if dist <= -max(0.5, 0.3 * a):
                    action = "reject"
                if far >= 0.25:
                    if self.beyond is None:
                        self.beyond = s
                    if s - self.beyond >= 6 and far >= max(0.5, 0.25 * a):
                        self.broken = s
                        action = "break"
                else:
                    self.beyond = None
            elif dist < -max(0.5, 0.3 * a):
                action = "reject"
                self.dead = True
            elif far <= 0.25 * a:
                self.retest = s if self.retest is None else self.retest
                self.bottom = far if self.bottom is None else min(far, self.bottom)
            elif self.retest is not None and far >= max(0.5, 0.4 * a):
                action = "retest"
                self.dead = True
        self.prev = s
        if action and action not in self.used:
            self.used.add(action)
            return action
        return None


class Engine:
    """One end-dated futures session. tick accepts an empty heartbeat or one fresh snapshot."""

    def __init__(self, daily=(), seconds=False):
        self.daily = daily
        self.seconds = seconds
        self.count = Counter()
        self.now = self.seen = -1
        self.bar = None
        self.current = None

    def reset(self, s):
        self.map = Levels()
        self.bars = []
        self.start = s - int(self.seconds)
        self.moved = s
        self.bar = Bar((s - int(self.seconds)) // 60)
        self.next = s
        self.current = None
        self.count["segments"] += 1

    def complete(self, external):
        b = self.bar
        if b.m * 60 < self.start:
            return
        b.volume = None
        b.source = "missing"
        if (
            external is not None
            and all(map(isfinite, external))
            and external[4] >= 0
            and abs(external[3] - b.c) <= 1.5
            and abs(external[0] - b.o) <= 2
        ):
            b.o, b.h, b.l, b.c, b.volume = external
            b.source = "bar"
        elif b.ok and b.v > 0 and (self.seconds or len(b.samples) >= 18):
            b.volume = b.v
            b.source = "second" if self.seconds else "proxy"
        self.count[b.source] += 1
        self.map.push(b.m, b.o, b.h, b.l, b.c, b.volume)
        vols = [u.volume for u in self.bars[-20:] if u.volume is not None]
        b.baseline = median(vols) if len(vols) >= 10 else None
        b.nq, b.rty, b.vix = self.nq, self.rty, self.vix if isfinite(self.vix) else None
        self.bars.append(b)
        if len(self.bars) > 90:
            self.bars.pop(0)

    def arm(self, s, p, wall):
        bars = self.bars
        if s < self.next or len(bars) < 20 or segment(s) - s < 120:
            return
        a = self.map.atr
        move = p - bars[-3].c
        if abs(move) < max(0.75, 0.8 * a):
            return
        d = 1 if move > 0 else -1
        extra = self.daily
        if wall:
            extra = extra + (("call_wall", wall[0], 5), ("put_wall", wall[1], 5))
        zones = self.map.zones(extra)
        z = focus(zones, p, d, a)
        if z is None:
            return
        self.current = Setup(s, d, z, a, zones, bars, self.seconds)
        self.count["approaches"] += 1
        self.next = s + 720

    def tick(self, s, quote=None, *, completed=None, wall=None, prev_wall=None):
        """quote = ES,NQ,RTY,VIX,ES volume increment. Missing optional data use NaN.

        completed is OHLCV for the previous completed minute on rollover.
        In second-bar mode the sample ending at s belongs to (s-1)//60.
        Decisions and executions still observe it no earlier than s.
        """
        if not self.now < s < 82800 or s != int(s):
            raise ValueError("Clock must advance within one session")
        self.now = s
        if quote is None or not segment(s):
            return
        p, nq, rty, vix, volume = quote
        if not (isfinite(p) and p > 0 and p * 4 % 1 == 0):
            raise ValueError("Invalid ES observation")
        if (
            self.bar is None
            or s - self.seen > MAX_GAP
            or s - self.moved >= 180
            or segment(s) != segment(self.seen)
            or jump(p, self.es)
        ):
            self.reset(s)
        new = (s - int(self.seconds)) // 60 != self.bar.m
        if new:
            self.complete(completed)
            self.bar = Bar((s - int(self.seconds)) // 60)
        if self.seen < 0 or p != self.es:
            self.moved = s
        self.seen, self.es, self.nq, self.rty, self.vix = s, p, nq, rty, vix
        self.bar.add(s, p, volume)
        if new:
            self.arm(s, p, wall)
        u = self.current
        if u is None:
            return
        family = u.observe(s, p)
        if u.dead:
            self.current = None
        if family and s - self.moved < 30 and segment(s) - s >= 90:
            self.count["trigger_" + family] += 1
            return self.offer(u, s, p, family, wall, prev_wall)

    def offer(self, u, s, p, family, wall, prev_wall):
        d, z, a = u.d, u.z, u.a
        side = -d if family in ("anticipate", "reject") else d
        rivals = sorted((v for v in u.zones if v != z), key=lambda v: abs(v.price - p))
        obstacles = [
            edge(v, side) for v in rivals if v.strength >= 3 and (edge(v, side) - p) * side > 0
        ]
        next_level = min(obstacles, key=lambda v: abs(v - p)) if obstacles else None
        swing = None
        if family == "reject":
            swing = edge(z, d) + d * u.peak
        if family == "retest":
            swing = edge(z, -d) + d * u.bottom
        choices = plans(family, side, p, z.lo, z.hi, swing=swing, next_level=next_level, scale=a)
        if not choices:
            return
        bars = self.bars
        b, r = self.bar, bars[-1]
        vols = [v.volume for v in bars[-20:] if v.volume is not None]
        base = median(vols) if len(vols) >= 10 else None
        pace = relative(
            b.v if b.ok else None, (base or 0) * max(0.15, ((s - int(self.seconds)) % 60 + 1) / 60)
        )
        price15 = next((y for t, y, _ in reversed(b.samples) if t <= s - 15), None)
        if price15 is None:
            price15 = next((y for t, y, _ in reversed(r.samples) if t <= s - 15), r.o)
        velocity = (p - price15) * d
        recent = bars[-5:]
        vol = relative(r.volume, r.baseline)
        now = dict(
            s=u.start,
            direction=d,
            touched=u.touched is not None,
            dwell=u.dwell,
            penetration=u.peak or 0,
            away=max(0, u.peak - (p - edge(z, d)) * d) if u.peak is not None else 0,
            wick=wick(d, b.o, b.h, b.l, p),
            body=(p - b.o) * d,
            close=(p - z.price) * d,
            volume=vol,
            pace=pace,
            velocity=velocity,
            vix=self.vix if isfinite(self.vix) else None,
        )
        info = dict(
            lo=z.lo,
            hi=z.hi,
            why=f"Nearest structural barrier or best distance-adjusted score. {z.explain()}",
            members=z.members,
            rivals=[(v.primary, v.price, v.strength) for v in rivals[:4]],
            ma=sorted(
                [
                    (k, val)
                    for v in u.zones
                    for k, val in v.members
                    if k.startswith(("sma_", "ema_"))
                ],
                key=lambda t: abs(t[1] - p),
            )[:8],
            atr=a,
            direction=d,
            recent=u.prior,
            current=now,
            wall=wall[:2] if wall else None,
        )
        x = memory(u.prior, d, s, a)
        x.update({"is_" + name: int(family == name) for name in FAMILIES})
        x.update(
            side=side,
            direction=d,
            minute=(s - int(self.seconds)) // 60,
            cash=int(55800 <= s < 79200),
            elapsed=s - u.start,
            touch_age=s - u.touched if u.touched is not None else -1,
            strength=z.strength,
            votes=z.families,
            members=len(z.members),
            has_ma=int(any(k.startswith(("sma_", "ema_")) for k, _ in z.members)),
            prior_level=int(z.primary.startswith("prior_")),
            swing_level=int(z.primary.startswith("swing")),
            round_level=int(z.primary.startswith("round")),
            vol_vwap=int("vwap" in z.primary),
            rival_distance=abs(rivals[0].price - p) / a if rivals else 100,
            rival_strength=rivals[0].strength if rivals else 0,
            distance=(p - z.price) * d / a,
            band=(z.hi - z.lo) / a,
            atr=a,
            velocity=velocity / a,
            dwell=u.dwell,
            penetration=now["penetration"] / a,
            retreat=now["away"] / a,
            failed_break=int(family == "reject" and u.broken is not None),
            partial_wick=now["wick"],
            partial_body=now["body"] / a,
            partial_range=(b.h - b.l) / a,
            close=(r.c - z.price) * d / a,
            wick=wick(d, r.o, r.h, r.l, r.c),
            body=(r.c - r.o) * d / a,
            candle_range=(r.h - r.l) / a,
            close_location=(r.c - r.l) / max(0.25, r.h - r.l),
            range5=(max(v.h for v in recent) - min(v.l for v in recent)) / a,
            compression=sum(v.h - v.l for v in recent) / (5 * a),
            efficiency=abs(p - bars[-6].c)
            / max(0.25, sum(abs(i.c - j.c) for i, j in zip(bars[-6:-1], recent)) + abs(p - r.c)),
            occupancy=sum(z.lo <= v.c <= z.hi for v in recent) / 5,
            overlaps=sum(max(i.l, j.l) <= min(i.h, j.h) for i, j in zip(bars[-6:-1], recent)) / 5,
            vol_source=int(r.source == "bar"),
            vol_known=int(vol is not None),
            vol_log=log1p(r.volume or 0),
            vol_relative=vol or 0,
            vol_pace=pace or 0,
            vol_partial_known=int(pace is not None),
            vol_effort=(vol or 0) / (1 + (r.h - r.l) / a),
            vol_pressure=sum(
                (v.volume or 0) * (v.c - v.o) * d / max(0.25, v.h - v.l) for v in recent
            )
            / max(1, sum(v.volume or 0 for v in recent)),
            vix=now["vix"] or 0,
            vix_available=int(now["vix"] is not None),
            vix_change=self.vix - bars[-5].vix if now["vix"] and bars[-5].vix else 0,
        )
        for n in (1, 3, 5, 15):
            x["move_" + str(n)] = d * (p - bars[-n].c) / a
        for name in ("nq", "rty"):
            q = getattr(self, name)
            prev = getattr(bars[-5], name)
            valid = isfinite(q) and isfinite(prev) and prev > 0
            x[name + "_valid"] = int(valid)
            x[name + "_move"] = d * 1e4 * (q / prev - 1) if valid else 0
            x[name + "_divergence"] = (
                x[name + "_move"] - d * 1e4 * (p / bars[-5].c - 1) if valid else 0
            )
        w = wall or (0,) * 9
        x.update(
            opt_present=int(bool(wall)),
            opt_wall=int(any(k.endswith("wall") for k, _ in z.members)),
            opt_call_distance=(w[0] - p) / a if wall else 0,
            opt_put_distance=(w[1] - p) / a if wall else 0,
            opt_call_concentration=w[2],
            opt_put_concentration=w[3],
            opt_expiry=w[4],
            opt_imbalance=w[5],
            opt_log_gamma=w[6],
            opt_prior=int(bool(wall and prev_wall)),
            opt_call_shift=w[7] - prev_wall[7] if wall and prev_wall else 0,
            opt_put_shift=w[8] - prev_wall[8] if wall and prev_wall else 0,
        )
        self.count["opportunities"] += 1
        self.count["actions"] += len(choices)
        self.count["volume_events"] += int(vol is not None)
        self.count["memory_events"] += int(bool(u.prior))
        self.count["wall_events"] += int(bool(wall))
        self.count["wall_focus"] += x["opt_wall"]
        return dict(
            s=s,
            mark=p,
            side=side,
            family=family,
            level=z.primary,
            price=z.price,
            x=x,
            detail=info,
            plans=choices,
        )


def features(event, plan):
    return dict(
        event["x"],
        plan_quick=int(plan["plan"] == "quick"),
        risk_pts=plan["risk_pts"],
        reward_ratio=plan["reward_pts"] / plan["risk_pts"],
        horizon=plan["horizon"],
    )
