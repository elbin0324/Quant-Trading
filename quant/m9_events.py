"""Model 9. Price-only reactions on one frozen ES band, before any order decisions."""

from __future__ import annotations

from math import isfinite

from .m2_sim import MAX_GAP, jump
from .m3_levels import TICK, Zone
from .m4_touch import _Visit
from .m5_exits import STALE, _last_move, end
from .m7_exit import eligible
from .m7_state import PLANS as ORIGINAL

PLANS = (*ORIGINAL, "fail_reject", "fail_break")
FAMILIES = ("rejection", "fail_reject", "break", "fail_break", "retest")
PRIMARY = 240
SECONDARY = 720


def clocks(day, t, p, i, lo, hi, price, d, atr):
    """Yield decisions from a validated, strictly ordered ES tape and contact index.

    The primary watch and its possible retest use the original Model 8 machine.
    A sustained rejection can now arm one opposite acceptance. After a break,
    the original machine already detects reversal, but the old panel recorded
    it as a rejection only within 240 seconds of contact. Keep that key, extend
    coverage to the retest deadline and give each reversal a single identity.
    """
    if not 0 <= i < len(t) or len(t) != len(p):
        raise ValueError("Expected an aligned contact")
    s = int(t[i])
    if (
        d not in (-1, 1)
        or not eligible(day, s)
        or not lo <= p[i] <= hi
        or not lo <= price <= hi
        or any(not isfinite(v) or v <= 0 or v % TICK for v in (lo, hi, price, p[i]))
        or not isfinite(atr)
        or atr <= 0
    ):
        raise ValueError("Invalid contact, band, direction or scale")
    zone = Zone("frozen", price, lo, hi, (), 4)
    visit = _Visit(s, i, zone, (), atr, [], (d, s, p[i], i))
    moved, previous, last = _last_move(day, t, p, i), float(p[i]), s
    swept = False
    parent, when, submitted = "", 0, False
    excursion = 0.0
    count = since = 0

    def signal(plan, family, side):
        return dict(
            plan=plan,
            trigger=now,
            family=family,
            side=side,
            sweep=plan == "sweep",
            parent_plan=parent,
            parent_trigger=when,
            parent_submitted=submitted,
            r_parent_age=float(now - when) if parent else 0.0,
            r_parent_excursion=excursion / atr,
        )

    # The end is a conservative bound on the array slice, never a required
    # amount of future data. All decisions, including expiry, use this prefix.
    latest = min(s + PRIMARY + SECONDARY, end(day, s) - 1845)
    k = t.searchsorted(latest, side="right")
    for now, mark in zip(t[i:k].tolist(), p[i:k].tolist(), strict=True):
        now = int(now)
        if now - last > MAX_GAP or now - moved >= STALE or jump(mark, previous):
            break
        if mark != previous:
            moved, previous = now, mark
        last = now
        fresh = now - moved < 30
        if parent and now > when + SECONDARY:
            break

        near = d * (mark - visit.near)
        far = d * (mark - visit.far)
        if parent == "reject":
            # Require a *new* contiguous run beyond the opposite edge. A tick
            # back on that edge resets both the duration and the sample count.
            excursion = max(excursion, -near)
            if far <= 0:
                count = 0
                continue
            if not count:
                since = now
            count += 1
            if count < 5 or now - since < 18 or far < visit.threshold:
                continue
            if fresh and far <= max(1.5, 1.75 * atr):
                yield signal("fail_reject", "fail_reject", d)
            break

        if parent == "break":
            excursion = max(excursion, far)
        if not parent and now > s + PRIMARY:
            break
        reaction = visit.observe(now, mark)
        if not swept and visit.broken is None and visit.peak > hi - lo and near < 0:
            swept = True
            yield signal("sweep", "rejection", -d)
        if reaction == "break":
            if fresh:
                yield signal("break", "break", d)
            # An internal acceptance can arm the old retest even when the
            # unchanged-price rule suppressed the original submission.
            parent, when, submitted, excursion = "break", now, fresh, far
        elif reaction == "retest" and fresh:
            yield signal("retest", "retest", d)
        elif reaction == "reject" and fresh:
            if parent == "break":
                if now <= s + PRIMARY:
                    yield signal("reject", "fail_break", -d)
                elif submitted:
                    yield signal("fail_break", "fail_break", -d)
            else:
                yield signal("reject", "rejection", -d)
                parent, when, submitted, excursion = "reject", now, True, -near
                continue
        if visit.dead:
            break
