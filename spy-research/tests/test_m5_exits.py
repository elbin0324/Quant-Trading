"""Independent streaming and paired execution checks on observed ES marks."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m5_exits import distance, eligible, end, replay, single

PAUSE, CONTINUOUS = "2021-06-25", "2021-06-28"
S = 57600


@unittest.skipUnless(RESEARCH, "research extra")
class Geometry(unittest.TestCase):
    def test_historical_segments_and_full_holds(self):
        times = [-1, 0, 80099, 80100, 80999, 81000, 82799, 82800]
        self.assertEqual([end(PAUSE, t) for t in times], [0, 80100, 80100, 0, 0, 82800, 82800, 0])
        self.assertEqual([end(CONTINUOUS, t) for t in times], [0] + [82800] * 6 + [0])
        for day, limit in ((PAUSE, 80100), (CONTINUOUS, 82800)):
            for minutes in (10, 30):
                last = limit - 60 * minutes - 45
                self.assertTrue(eligible(day, last, minutes))
                self.assertFalse(eligible(day, last + 1, minutes))
        self.assertFalse(eligible(PAUSE, 80100, 10))
        self.assertTrue(eligible(PAUSE, 81000, 10))
        self.assertFalse(eligible(PAUSE, 81000, 30))
        self.assertTrue(eligible(CONTINUOUS, 80100, 10))

    def test_stop_floors_rounding_and_excess_risk(self):
        self.assertEqual(distance(0.5, 10), 3)
        self.assertEqual(distance(0.5, 30), 5)
        self.assertEqual(distance(1.50001, 10), 3.25)
        self.assertEqual(distance(2.01, 30), 7.25)
        for minutes, factor in ((10, 2), (30, 3.5)):
            self.assertEqual(distance(20 / factor, minutes), 20)
            self.assertIsNone(distance(20.01 / factor, minutes))
        for bad in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                distance(bad, 10)
        with self.assertRaises(ValueError):
            distance(1, 5)
        with self.assertRaises(ValueError):
            eligible(PAUSE, 1, 60)


@unittest.skipUnless(RESEARCH, "research extra")
class Paths(unittest.TestCase):
    def pair(self, seconds, moves, *, day=CONTINUOUS, s=S, i=0, delay=6, minutes=10, pts=3.0):
        t, p = s + np.asarray(seconds), 5000.0 + np.asarray(moves)
        out = replay(day, t, p, i, minutes, pts, delay)
        self.assertEqual(set(out), {1, -1})
        for side in out:
            self.assertEqual(out[side], single(day, t, p, i, minutes, pts, side, delay))
            self.assertEqual(
                set(out[side]),
                {"entry_s", "entry", "exit_s", "exit", "reason", "stop", "stop_trigger_s", "gross"},
            )
        return out

    def test_fill_anchored_stops_both_directions_and_delays(self):
        # See docs/m5-exits.md. The rebound after a trigger cannot revoke the order.
        moves = np.array([0, 0.5, 1, -2, -2.75, 0.25, -2.25, 4.25, 4.75])
        t = np.arange(0, 27, 3)
        for sign in (1, -1):
            base = self.pair(t, moves * sign)
            first, second = base[sign], base[-sign]
            self.assertEqual(first["entry_s"], S + 6)
            self.assertEqual(first["entry"], 5000 + sign)
            self.assertEqual(first["stop"], 5000 - 2 * sign)
            self.assertEqual(second["stop"], 5000 + 4 * sign)
            self.assertEqual((first["stop_trigger_s"], first["exit_s"]), (S + 9, S + 12))
            self.assertEqual((second["stop_trigger_s"], second["exit_s"]), (S + 21, S + 24))
            for item in base.values():
                self.assertEqual((item["reason"], item["gross"]), ("stop", -18.75))
            self.assertEqual(first, self.pair(t[:5], moves[:5] * sign)[sign])
            slow = self.pair(t, moves * sign, delay=12)[-sign]
            self.assertEqual((slow["entry_s"], slow["entry"]), (S + 12, 5000 - 2.75 * sign))
            self.assertEqual((slow["stop_trigger_s"], slow["exit_s"]), (S + 15, S + 21))
            self.assertEqual((slow["reason"], slow["gross"]), ("stop", -35))

    def test_first_observed_time_exit_from_irregular_entry(self):
        for minutes in (10, 30):
            t = np.r_[0, 3, 8, np.arange(9, minutes * 60 + 25, 7)]
            moves = np.arange(len(t)) % 2 * 0.25
            moves[2] = 1
            out = self.pair(t, moves, minutes=minutes, pts=5)
            for side in (1, -1):
                r = out[side]
                self.assertEqual(r["reason"], "time")
                self.assertEqual(r["entry_s"], S + 8)
                self.assertEqual(r["exit_s"], S + t[t >= 8 + 60 * minutes][0])
                self.assertIsNone(r["stop_trigger_s"])
            self.assertEqual(out[1]["gross"], -out[-1]["gross"])

    def test_stop_and_time_priority(self):
        t = np.arange(610)
        for at, reason in ((603, "stop"), (605, "time"), (606, "time")):
            moves = (t % 2) * 0.25
            moves[at:] = -3
            r = self.pair(t, moves)[1]
            self.assertEqual((r["reason"], r["exit_s"]), (reason, S + 606))
            self.assertEqual(r["stop_trigger_s"], S + at if at < 606 else None)

    def test_pending_cancel_and_held_gap(self):
        for times, moves in (([0, 11], [0, 1]), ([0, 3, 6], [0, -25.25, 1])):
            r = self.pair(times, moves)[1]
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", S + times[1], 0))
            for name in ("entry_s", "entry", "exit", "stop", "stop_trigger_s"):
                self.assertIsNone(r[name])
        r = self.pair([0, 10, 21], [0, 25, 24])[1]
        self.assertEqual((r["entry"], r["exit_s"], r["reason"]), (5025, S + 21, "gap"))
        self.assertEqual(r["gross"], -5)
        for offset, move in ((20, 3), (12, -28)):
            r = self.pair([0, 6, 9, offset], [0, 0, -3, move])[1]
            self.assertEqual((r["reason"], r["stop_trigger_s"]), ("gap", S + 9))
            self.assertEqual((r["exit_s"], r["gross"]), (S + offset, move * 5))

    def test_no_mark_or_post_break_mark_cannot_close(self):
        for day, limit in ((PAUSE, 80100), (CONTINUOUS, 82800)):
            start = limit - 645
            for late in ([], [645, 1545]):
                r = self.pair([0, 6, *late], [0, 1] + [3] * len(late), day=day, s=start)[1]
                self.assertEqual((r["reason"], r["exit_s"]), ("unresolved", limit))
                self.assertEqual(r["entry"], 5001)
                self.assertIsNone(r["exit"])
                self.assertIsNone(r["gross"])
            r = self.pair([0, 645], [0, 0], day=day, s=start)[-1]
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", limit, 0))

    def test_full_age_of_a_frozen_mark(self):
        # At confirmation the price has already been unchanged for 27 seconds.
        t = np.arange(-27, 159, 3)
        moves = np.zeros(len(t))
        moves[-1] = 1
        r = self.pair(t, moves, i=9)[1]
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("gap", S + 156, 5))
        t = np.arange(0, 636, 3)
        flat = np.zeros(len(t))
        self.assertEqual(self.pair(t, flat)[1]["reason"], "unresolved")
        flat[-1] = -0.25
        r = self.pair(t, flat)[1]
        self.assertEqual((r["reason"], r["exit_s"]), ("gap", S + 633))
        # A pre-signal outage restarts the flat-price timer.
        r = self.pair([-200, 0, 6, 9], [0, 0, 0, 1], i=1)[1]
        self.assertEqual(r["reason"], "unresolved")

    def test_randomized_irregular_paths_match_single_side_replay(self):
        rng = np.random.default_rng(510)
        for k in range(120):
            t = np.cumsum(rng.integers(1, 9, size=510))
            moves = np.cumsum(rng.integers(-3, 4, size=len(t))) * 0.25
            if k % 5 == 0:
                t[rng.integers(6, 170) :] += 11
            if k % 7 == 0:
                moves[2:90] = moves[1]
            if k % 11 == 0:
                moves[rng.integers(6, 130) :] += 41
            self.pair(
                t - t[5],
                moves,
                i=5,
                s=78255 if k % 4 == 0 else S,
                day=PAUSE if k % 3 == 0 else CONTINUOUS,
                delay=6 if k % 4 < 2 else 12,
                minutes=10 if k % 2 else 30,
                pts=float(rng.integers(20, 81)) * 0.25,
            )

    def test_invalid_execution_request(self):
        for kw in (dict(pts=None), dict(pts=0.1), dict(pts=20.25), dict(delay=7), dict(s=82700)):
            with self.assertRaises(ValueError):
                self.pair([0, 6], [0, 0], **kw)
        with self.assertRaises(ValueError):
            single(CONTINUOUS, np.array([0]), np.array([5000]), 0, 10, 3, 0)
