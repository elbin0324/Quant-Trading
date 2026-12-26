"""Price Model 9 exits on synthetic ES paths, including pending orders."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant import m7_exit
    from quant.m9_exit import EXITS, plans, replay

OLD, NEW = "2021-06-25", "2021-06-28"
REF = 5000.0


def offer(**changes):
    values = dict(
        date=NEW,
        s=0,
        trigger=0,
        trigger_mark=REF,
        side=1,
        d=-1,
        plan="reject",
        family="rejection",
        lo=REF - 0.5,
        hi=REF + 0.5,
        atr=1.0,
        z_pts=6.0,
    )
    values.update(changes)
    return SimpleNamespace(**values)


def sample(times, changes, *, side=1, delay=6, **kwargs):
    row = offer(side=side, **kwargs)
    return replay(np.asarray(times), REF + side * np.asarray(changes), row, delay)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Instructions(unittest.TestCase):
    def test_prefix_rounding_and_actual_fill(self):
        # The adverse extreme before contact and during entry latency is ignored.
        t = np.arange(0, 24, 3)
        for side in (1, -1):
            p = REF + side * np.array([-18, 0, -4, 0, -10, 1, 7, 6])
            row = offer(s=3, trigger=9, side=side, atr=1.03, z_pts=6.25)
            prefix = plans(t[:4], p[:4], row)
            self.assertEqual(tuple(prefix), EXITS)
            self.assertEqual(plans(t, p, row), prefix)
            self.assertEqual(prefix["quick"]["max_minutes"], 10)
            self.assertEqual(prefix["stall"]["stall_minutes"], 10)
            self.assertEqual(prefix["trail"]["lock_pts"], 1.25)
            for delay in (6, 12):
                for name, r in replay(t, p, row, delay).items():
                    self.assertEqual({k: r[k] for k in prefix[name]}, prefix[name])
                    self.assertEqual(r["anchor"], REF - 4 * side)
                    self.assertFalse(r["clipped"])
                    width = 6.25 if name in ("base", "uncap") else 4.75
                    self.assertEqual(r["stop_pts"], width)
                    self.assertEqual(r["stop"], r["entry"] - side * width)
                    if name in ("scalp", "quick"):
                        self.assertEqual(r["target_pts"], 3.25)
                    elif name in ("base", "stop"):
                        self.assertEqual(r["target_pts"], 6.25)
                    else:
                        self.assertIsNone(r["target_pts"])
                        self.assertIsNone(r["target"])

    def test_floor_zone_edge_and_risk_ceiling(self):
        t, p = np.array([0]), np.array([REF])
        for atr, lo, width, clipped in (
            (0.125, 4999, 4, False),
            (2.26, 4999, 4.75, False),
            (1, 4993, 7.5, False),
            (1, 4980.5, 20, False),
            (1, 4980.25, 20, True),
            (1, 4978, 20, True),
        ):
            row = offer(atr=atr, lo=lo, z_pts=m7_exit.distance(atr))
            r = plans(t, p, row)["runner"]
            self.assertEqual((r["stop_pts"], r["anchor"], r["clipped"]), (width, lo, clipped))
        # Side reversal on the identical contact changes the adverse boundary.
        row = offer(hi=5006.5, side=-1)
        self.assertEqual(plans(t, p, row)["runner"]["stop_pts"], 7)
        self.assertEqual(plans(t, p, row)["base"]["stop_pts"], 6)

    def test_invalid_inputs(self):
        for kw in (
            dict(atr=-1),
            dict(atr=float("nan")),
            dict(atr=2),
            dict(side=0),
            dict(lo=5000.25),
            dict(hi=5000.4),
            dict(trigger_mark=4999),
            dict(s=1),
            dict(trigger=0.25),
            dict(trigger=1),
            dict(delay=3),
        ):
            with self.assertRaises(ValueError):
                sample([0], [0], **kw)
        for t, move in (([0], []), ([], []), ([80956], [0])):
            with self.assertRaises(ValueError):
                s = t[0] if t else 0
                sample(t, move, s=s, trigger=s)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Execution(unittest.TestCase):
    def test_different_first_orders_on_one_entry(self):
        for side in (-1, 1):
            r = sample([0, 6, 9, 10, 12, 15, 18, 21], [0, 1, 4, -3.25, -2.75, 7, 8, 10], side=side)
            self.assertEqual({v["entry"] for v in r.values()}, {REF + side})
            for name, reason, mark, fill, gross in (
                ("base", "target", 15, 18, 35),
                ("stop", "stop", 10, 15, 30),
                ("scalp", "target", 9, 12, -18.75),
            ):
                trade = r[name]
                self.assertEqual((trade["reason"], trade["barrier_s"]), (reason, mark))
                self.assertEqual((trade["exit_s"], trade["gross"]), (fill, gross))
            self.assertEqual(r["scalp"]["low"], -21.25)
            self.assertEqual(r["scalp"]["high"], 15)
            self.assertEqual(r["scalp"]["intra_drawdown"], 36.25)
            self.assertEqual(r["uncap"]["reason"], "unresolved")

    def test_lock_ratchet_and_no_replacement_of_pending_order(self):
        for side in (-1, 1):
            for moves, kind, at, gross in (
                ([0, 0, 3.75, 0, 4, 1, -2], "trail", 18, -10),
                ([0, 0, 4, 8, 5, 4, 7], "trail", 18, 35),
                ([0, 0, 4, -5, -6, 7, 8], "trail", 12, -30),
                ([0, 0, 3.75, -4, 6, 7, 8], "stop", 12, 30),
            ):
                r = sample([0, 6, 9, 12, 15, 18, 21], moves, side=side)["trail"]
                self.assertEqual((r["reason"], r["barrier_s"], r["gross"]), (kind, at, gross))
                self.assertEqual(r["stop"], REF - 4 * side)
            # A rebound through both the initial stop and new highs cannot
            # replace an already pending stress order at t=18.
            r = sample(
                [0, 6, 12, 15, 18, 19, 21, 25], [0, 1, 0, 4, 1, -5, 9, 2], side=side, delay=12
            )["trail"]
            self.assertEqual((r["reason"], r["barrier_s"], r["exit_s"]), ("trail", 18, 25))
            self.assertEqual((r["low"], r["high"], r["gross"]), (-25, 45, 10))

    def test_one_failed_thesis_check(self):
        t = np.arange(0, 625, 6)
        t[t == 606] = 608
        for peak, mark, reason in (
            (1.75, -1, "stall"),
            (2, -1, "unresolved"),
            (0.25, -0.75, "unresolved"),
            (0.25, -4, "stop"),
        ):
            move = t % 12 / 24
            move[t == 6] = 0
            move[t == 30] = peak
            move[t == 608] = mark
            move[t >= 612] = -2
            r = sample(t, move)
            self.assertEqual((r["quick"]["reason"], r["quick"]["exit_s"]), ("time", 608))
            self.assertEqual(r["stall"]["reason"], reason)
            if reason != "unresolved":
                self.assertEqual((r["stall"]["barrier_s"], r["stall"]["exit_s"]), (608, 612))
            else:
                self.assertIsNone(r["stall"]["barrier_s"])

    def test_quick_clock_segment_end_and_barrier_priority(self):
        for day, limit in ((OLD, 80100), (NEW, 82800)):
            s = limit - 1845
            for delay in (6, 12):
                for name, due in (("quick", delay + 600), ("runner", 1815)):
                    t = np.arange(due + 7)
                    for hit, reason in (
                        (due - delay // 2, "stop"),
                        (due - 1, "time"),
                        (due, "time"),
                    ):
                        move = (t % 2) * 0.25
                        move[hit:] = -4
                        r = sample(s + t, move, s=s, trigger=s, delay=delay, date=day)[name]
                        self.assertEqual(
                            (r["reason"], r["exit_s"], r["gross"]), (reason, s + due, -20)
                        )
                        self.assertEqual(r["barrier_s"], s + hit if hit < due else None)
        # Later prices cannot turn the quick timeout into a stop order.
        t = np.arange(0, 5410, 3)
        move = t % 2 * 0.25
        move[t >= 609] = -4
        r = sample(t, move)
        self.assertEqual((r["quick"]["reason"], r["quick"]["barrier_s"]), ("time", None))
        self.assertEqual((r["scalp"]["reason"], r["scalp"]["barrier_s"]), ("stop", 609))

    def test_cancel_gap_and_unresolved(self):
        for t, move in (([0, 11], [0, 0]), ([0, 6], [0, 25.25]), ([0], [0])):
            for r in sample(t, move).values():
                self.assertEqual((r["entry"], r["reason"], r["gross"]), (None, "cancel", 0))
                self.assertIsNone(r["stop"])
        for t, move in (([0, 6, 9, 20], [0, 0, -6, -8]), ([0, 6, 9, 12], [0, 0, -6, -32])):
            for r in sample(t, move).values():
                self.assertEqual((r["reason"], r["barrier_s"], r["exit_s"]), ("gap", 9, t[-1]))
                self.assertEqual((r["low"], r["gross"]), (move[-1] * 5, move[-1] * 5))
        t = np.arange(0, 225, 3)
        move = np.zeros(len(t))
        move[-1] = 0.25
        for r in sample(t, move, s=174, trigger=174).values():
            self.assertEqual((r["reason"], r["exit_s"]), ("cancel", 222))
        for r in sample(t, move).values():
            self.assertEqual((r["reason"], r["exit_s"]), ("gap", 222))
        for r in sample(t[:-1], move[:-1]).values():
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("unresolved", 82800, None))
            self.assertIsNone(r["intra_drawdown"])


def stream(t, p, row, delay, rule):
    """Independent order-by-order reference on ordinary Python lists."""
    i = t.index(row.trigger)
    limit = 80100 if row.date == OLD else 82800
    moved = last = row.trigger
    previous = p[i]
    for j in reversed(range(i)):
        if moved - t[j] > 10 or p[j] != previous:
            break
        moved = t[j]
    result = dict(
        rule,
        entry_s=None,
        entry=None,
        exit_s=limit,
        exit=None,
        reason="cancel",
        barrier_s=None,
        gross=0.0,
        stop=None,
        target=None,
        low=None,
        high=None,
        intra_drawdown=None,
    )
    peak = low = drawdown = 0
    ready = order = None
    checked = False
    stop = -rule["stop_pts"]
    for now, mark in zip(t[i + 1 :], p[i + 1 :], strict=True):
        if now >= limit:
            break
        stale = now - moved >= 180
        if stale and mark == previous:
            continue
        gap = stale or now - last > 10 or abs(mark - previous) > 0.005 * previous
        if mark != previous:
            moved = now
        last, previous = now, mark
        if result["entry"] is None:
            if gap:
                result["exit_s"] = now
                break
            if now >= row.trigger + delay:
                result.update(
                    entry_s=now,
                    entry=mark,
                    stop=mark + row.side * stop,
                    reason="unresolved",
                    gross=None,
                )
                due = min(now + 60 * rule["max_minutes"], limit - 30)
                if rule["target_pts"] is not None:
                    result["target"] = mark + row.side * rule["target_pts"]
            continue

        gain = row.side * (mark - result["entry"])
        peak = max(peak, gain)
        low = min(low, gain)
        drawdown = max(drawdown, peak - gain)
        if gap:
            reason = "gap"
        elif result["barrier_s"] is not None and ready <= min(now, due):
            reason = order
        elif now >= due:
            reason = "time"
        elif result["barrier_s"] is not None:
            continue
        else:
            if rule["arm_pts"] is not None and gain >= rule["arm_pts"]:
                stop = max(stop, rule["lock_pts"], gain - rule["trail_pts"])
            if gain <= stop:
                order = "trail" if stop > 0 else "stop"
            elif rule["target_pts"] is not None and gain >= rule["target_pts"]:
                order = "target"
            elif rule["stall_minutes"] and not checked and now - result["entry_s"] >= 600:
                checked = True
                if peak >= rule["stop_pts"] / 2 or gain > -rule["stop_pts"] / 4:
                    continue
                order = "stall"
            else:
                continue
            result["barrier_s"] = now
            ready = now + delay // 2
            continue
        result.update(
            exit_s=now,
            exit=mark,
            reason=reason,
            gross=5 * gain,
            low=5 * low,
            high=5 * peak,
            intra_drawdown=5 * drawdown,
        )
        break
    return result


@unittest.skipUnless(RESEARCH, "research dependencies")
class IndependentReplay(unittest.TestCase):
    def test_irregular_paths_match_stream_and_original_control(self):
        rng = np.random.default_rng(904)
        families = ["rejection", "break", "fail_reject", "fail_break", "retest"]
        for n in range(100):
            date, limit = (NEW, 82800) if n % 2 else (OLD, 80100)
            trigger = limit - 1845 if n % 4 < 2 else 57600
            t = np.cumsum(rng.integers(1, 11, size=1100))
            t += trigger - t[10]
            p = REF + np.cumsum(rng.integers(-3, 4, size=len(t))) * 0.25
            p += REF - p[1]
            if n % 3 == 0:
                p[11:] = p[10] + rng.integers(-5, 5, size=len(t) - 11) * 0.25
            if n % 7 == 0:
                t[rng.integers(11, 100) :] += 11
            if n % 9 == 0:
                p[12:56] = p[11]
            if n % 11 == 0:
                p[rng.integers(11, 100) :] += 50
            if n % 13 == 0:
                t, p = t[: 11 + n % 10], p[: 11 + n % 10]
            t.flags.writeable = p.flags.writeable = False
            atr = float(rng.uniform(0.5, 4.5))
            for side in (1, -1):
                row = offer(
                    date=date,
                    s=t[1],
                    trigger=trigger,
                    trigger_mark=p[10],
                    side=side,
                    atr=atr,
                    z_pts=m7_exit.distance(atr),
                    family=families[n % 5],
                )
                instructions = plans(t[:11], p[:11], row)
                for delay in (6, 12):
                    actual = replay(t, p, row, delay)
                    for name, rule in instructions.items():
                        expected = stream(t.tolist(), p.tolist(), row, delay, rule)
                        self.assertEqual(actual[name], expected, (n, name, side, delay))
                    old = m7_exit.replay(date, t, p, 10, row.z_pts, delay)
                    if old["reason"] in ("upper", "lower"):
                        favorable = (old["reason"] == "upper") == (side == 1)
                        old["reason"] = "target" if favorable else "stop"
                    if old["gross"] is not None:
                        old["gross"] *= side
                    self.assertEqual({k: actual["base"][k] for k in old}, old)


if __name__ == "__main__":
    unittest.main()
