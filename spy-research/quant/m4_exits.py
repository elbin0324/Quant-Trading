"""Model 4 signal-time exits and delayed ES paths, valued at one simulated MES."""

from __future__ import annotations

from math import ceil, floor, isfinite, pi

import numpy as np

from .m2_sim import COST, MAX_GAP, USD, segment
from .m2_sim import Attempt as BaseAttempt

PLAN_NAMES = ("scalp", "structure", "clock", "runner")
TICK = 0.25


def _up(x):
    return TICK * ceil(x / TICK)


def plans(event):
    """Freeze alternatives using only the confirmed reaction and its level map."""
    result = dict.fromkeys(PLAN_NAMES)
    s, side, mark = event["s"], event["side"], event["mark"]
    lo, hi, atr = event["lo"], event["hi"], event["atr"]
    wick, obstacle = event.get("swing"), event.get("next_level")
    if (
        event["family"] not in ("reject", "break", "retest")
        or side not in (-1, 1)
        or not isfinite(s)
        or int(s) != s
        or lo > hi
        or not isfinite(atr)
        or atr <= 0
        or any(
            not isfinite(x) or x <= 0 or x % TICK
            for x in (mark, lo, hi, wick, obstacle)
            if x is not None
        )
    ):
        raise ValueError("Expected a confirmed reaction, positive ATR and tick prices")
    near, far = (hi, lo) if side == 1 else (lo, hi)
    distance = side * (mark - near)
    if distance <= 0 or not segment(s) or segment(s) - s < 90:
        return result

    a = max(0.5, atr)
    adverse = max(side * (mark - far), 0 if wick is None else side * (mark - wick))
    room = float("inf") if obstacle is None else side * (obstacle - mark) - TICK
    scalp = max(2, a, distance + TICK)
    structure = max(3.5, 2.25 * a, adverse + 0.35 * a)
    intraday = max(5, 3.5 * a, adverse + 0.5 * a)
    for name, raw, cap, shortest, longest in (
        ("scalp", scalp, 10, 5, 10),
        ("structure", structure, 15, 20, 45),
        ("clock", intraday, 20, 60, 120),
        ("runner", intraday, 20, 60, 120),
    ):
        risk = _up(raw)
        if risk > cap:
            continue
        reward = 0.0
        if name in ("scalp", "structure"):
            # At the decision mark, a net win must cover a net loss at our stop.
            required = max(3.5, 1.25 * risk, risk + 2 * COST / USD)
            wanted = max(required, 1.5 * risk if name == "scalp" else 2 * risk)
            reward = TICK * floor(min(room, _up(wanted)) / TICK)
            if reward < required:
                continue
        minutes = round(8 / pi * risk * (reward or 2 * risk) / a**2)
        result[name] = dict(
            plan=name,
            stop=float(mark - side * risk),
            target=float(mark + side * reward) if reward else None,
            horizon=60 * min(longest, max(shortest, minutes)),
            risk=round(USD * risk + COST, 2),
            risk_pts=risk,
            reward_pts=reward,
            arm_pts=_up(1.5 * risk) if name == "runner" else 0.0,
            trail_pts=risk if name == "runner" else 0.0,
        )
    return result


def _check_execution(delay, cost):
    if delay not in (6, 12) or not isfinite(cost) or cost < 0:
        raise ValueError("Expected a six- or twelve-second delay and nonnegative cost")


def _close(row, entry_s, entry, s, price, reason, trigger, stop, best, worst, cost):
    side, target = row["side"], row["target"]
    if reason == "gap" and trigger is None and target is not None and side * (price - target) > 0:
        # A resting limit cannot earn the favorable overshoot of a returning print.
        price = target
    points = side * (price - entry)
    gross = float(points * USD)
    return dict(
        reason=reason,
        entry_s=int(entry_s),
        entry=float(entry),
        entry_slip_pts=float(side * (entry - row["mark"])),
        exit_s=int(s),
        exit=float(price),
        hold_s=int(s - entry_s),
        stop_trigger_s=trigger,
        stop_at_exit=float(stop),
        mfe_pts=float(max(best, points)),
        mae_pts=float(abs(min(worst, points))),
        gross=gross,
        cost=cost,
        net=round(gross - cost, 2),
    )


def _ratchet(row, entry, best):
    side, stop = row["side"], row["stop"]
    if row["trail_pts"] and best >= row["arm_pts"]:
        stop = side * max(side * stop, side * entry + best - row["trail_pts"])
    return stop


class Attempt(BaseAttempt):
    """Advance event | plan on fresh marks. No stop update after a trigger."""

    def __init__(self, row, delay=6, *, cost=COST):
        _check_execution(delay, cost)
        super().__init__(row.copy(), delay)
        self.cost = cost
        self.best = self.worst = 0.0

    def advance(self, s, price):
        out = super().advance(s, price)
        if out is None and self.entry_s >= 0:
            move = self.side * (price - self.entry)
            self.best, self.worst = max(self.best, move), min(self.worst, move)
            if self.stop_due < 0:
                self.row["stop"] = _ratchet(self.row, self.entry, self.best)
        return out

    def exit(self, s, price, reason):
        trigger = int(self.stop_due - self.delay // 2) if self.stop_due >= 0 else None
        return _close(
            self.row,
            self.entry_s,
            self.entry,
            s,
            price,
            reason,
            trigger,
            self.row["stop"],
            self.best,
            self.worst,
            self.cost,
        )


def _first(mask):
    if not len(mask):
        return 0
    j = int(mask.argmax())
    return j if mask[j] else len(mask)


def _window(t, p, i, end, limit):
    """Return the continuous prefix and first tradable mark after an outage, if any."""
    u, v = t[i:end], p[i:end]
    moves = np.diff(v)
    moved = np.empty_like(u)
    moved[0] = u[0]
    moved[1:] = np.where(moves != 0, u[1:], u[0])
    np.maximum.accumulate(moved, out=moved)
    stale = u[1:] - moved[:-1] >= 180
    j = _first((np.diff(u) > MAX_GAP) | (abs(moves) > 0.005 * v[:-1]) | stale)
    if j == len(moves):
        return end, None
    cut = k = i + j + 1
    if stale[j] and moves[j] == 0:
        # A frozen feed may resume after the scheduled deadline.
        k += _first(p[k : t.searchsorted(limit)] != p[k])
    gap = None if k >= len(t) or t[k] >= limit else (int(t[k]), float(p[k]))
    return cut, gap


def _path(row, delay, cost, u, v, x, peak, trough, gap):
    entry_s, entry, side = int(u[0]), float(v[0]), row["side"]
    due = min(entry_s + row["horizon"], segment(row["s"]) - 20)
    deadline = int(u.searchsorted(due))
    breached = x <= side * (row["stop"] - entry)
    if row["trail_pts"]:
        breached |= (peak >= row["arm_pts"]) & (x <= peak - row["trail_pts"])
    j = _first(breached)
    target = row["target"]
    hit = len(x) if target is None else 1 + _first(x[1:] >= side * (target - entry) + TICK)

    trigger = None
    k, reason = deadline, "time"
    if hit < len(x) and hit <= deadline and hit < j:
        k, reason = hit, "target"
    elif j < deadline:
        trigger = int(u[j])
        stop_due = trigger + delay // 2
        if stop_due <= due:
            k, reason = int(u.searchsorted(stop_due)), "stop"

    if k < len(x):
        s, price = int(u[k]), target if reason == "target" else float(v[k])
    elif gap is not None:
        s, price = gap
        reason = "gap"
    else:
        return dict(reason="unresolved", entry_s=entry_s, entry=entry, exit_s=segment(row["s"]))
    # Freeze the stop at the trigger. Excursions include any movement during the
    # stop delay but exclude a limit confirmation's overshoot.
    stop = _ratchet(row, entry, peak[max(0, j - 1) if trigger is not None else k - 1])
    return _close(
        row,
        entry_s,
        entry,
        s,
        price,
        reason,
        trigger,
        stop,
        peak[k - 1],
        trough[k - 1],
        cost,
    )


def label(event, t, p, delay=6, *, cost=COST):
    """Label every eligible plan on sorted session seconds t and observed ES prices p."""
    _check_execution(delay, cost)
    i, s = event["i"], event["s"]
    if len(t) != len(p) or not 0 <= i < len(t) or t[i] != s or p[i] != event["mark"]:
        raise ValueError("Execution tape must include the aligned decision mark")
    choices = plans(event)
    active = [plan for plan in choices.values() if plan is not None]
    if not active:
        return choices
    limit = segment(s)
    e = int(t.searchsorted(s + delay))
    if e >= len(t) or t[e] >= limit:
        end = e
    else:
        due = min(int(t[e]) + max(a["horizon"] for a in active), limit - 20)
        end = int(t.searchsorted(due))
        if end < len(t) and t[end] < limit:
            end += 1
    cut, gap = _window(t, p, i, end, limit)
    if e >= cut:
        cancel = dict(
            reason="cancel", exit_s=gap[0] if gap else limit, gross=0.0, cost=0.0, net=0.0
        )
        for plan in active:
            plan.update(cancel)
        return choices
    u, v = t[e:cut], p[e:cut]
    x = event["side"] * (v - v[0])
    peak, trough = np.maximum.accumulate(x), np.minimum.accumulate(x)
    for plan in active:
        plan.update(_path(event | plan, delay, cost, u, v, x, peak, trough, gap))
    return choices
