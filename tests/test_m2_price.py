import math
import unittest
from dataclasses import FrozenInstanceError

from quant.m2_price import CASH, FEATURE_NAMES, Engine

START = 300
CONTACT = START + 20
SUPPORT = 5000.0
NORMAL = (5001, 5002.25, 5000, 5001)
REJECTION = (5000.75, 4999.5, 5001.25, 5000.75)
BREACH = (5001, 5001.25, 4999.25, 4999.5)
ACCEPT = (4999.5, 4999.75, 4998.75, 4999)
RETURN = (4999, 4999.75, 4998.75, 4999.25)
RECLAIM = (4999.5, 4999.25, 5001, 5000.75)


def reflect(p, d):
    return SUPPORT + d * (p - SUPPORT)


def tick(engine, s, p, d=1):
    return engine.update(s, reflect(p, d), 15000, math.nan, math.nan)


def candle(engine, m, prices, d=1):
    for j in range(20):
        event = tick(engine, m * 60 + j * 3, prices[j // 5], d)
        if event:
            raise AssertionError(f"Unexpected setup at {event.s}")


def warm(d=1, start=START, prices=NORMAL):
    engine = Engine()
    for i in range(20):
        candle(engine, start + i, prices, d)
    return engine


def arm(*bars, d=1, start=START):
    engine = warm(d, start)
    for i, b in enumerate(bars):
        candle(engine, start + 20 + i, b, d)
    return engine, (start + 20 + len(bars)) * 60


class PriceTests(unittest.TestCase):
    def test_rejections_mirror_and_use_only_completed_candle(self):
        for d in (1, -1):
            e, t = arm(REJECTION, d=d)
            self.assertIsNone(tick(e, t, 5001.5, d))
            self.assertIn("Confirming rejection", e.status())
            event = tick(e, t + 3, 5001.75, d)
            self.assertEqual((event.s, event.kind, event.side), (t + 3, "rejection", d))
            self.assertEqual(event.source, "range_low" if d == 1 else "range_high")
            self.assertEqual(event.level, SUPPORT)
            self.assertEqual(event.stop, reflect(4999, d))
            self.assertEqual(event.target, reflect(5007.25, d))
            self.assertEqual(event.horizon, 720)
            self.assertEqual(tuple(event.features), FEATURE_NAMES)
            self.assertTrue(all(map(math.isfinite, event.features.values())))
            self.assertEqual(event.features["rejection"], 1.0)
            self.assertEqual(event.features["reward_risk"], 2.0)
            self.assertEqual(event.features["accepted"], 0.0)
            self.assertGreater(event.features["penetration"], 0)
            self.assertEqual(event.features["age"], 1 / 8)
            self.assertEqual(event.features["trigger_delay"], 3 / 60)
            with self.assertRaises(FrozenInstanceError):
                event.side = -d
            # Later observations cannot change the frozen decision or
            # create duplicate events from the same test.
            before = event.features.copy()
            for dt in range(6, 60, 3):
                self.assertIsNone(tick(e, t + dt, 5000 + dt, d))
            self.assertEqual(before, event.features)

    def test_break_failure_before_and_after_acceptance(self):
        for d in (1, -1):
            for accepted in (False, True):
                bars = (BREACH, ACCEPT, RECLAIM) if accepted else (BREACH, RECLAIM)
                e, t = arm(*bars, d=d)
                self.assertIsNone(tick(e, t, 5001.25, d))
                event = tick(e, t + 3, 5001.5, d)
                self.assertEqual((event.kind, event.side), ("failure", d))
                self.assertEqual(event.features["failure"], 1)
                self.assertEqual(event.features["accepted"], float(accepted))
                self.assertEqual(event.level, SUPPORT)
                self.assertEqual(event.stop, reflect(4998.25 if accepted else 4998.75, d))

    def test_retest_needs_another_candle_after_two_closes(self):
        for d in (1, -1):
            e, t = arm(BREACH, ACCEPT, d=d)
            # The second close has a wick close enough to test the band.
            # It may confirm acceptance but cannot already be the retest.
            self.assertIsNone(tick(e, t, 4998.5, d))
            self.assertIsNone(tick(e, t + 3, 4998.25, d))
            self.assertIn("Accepted break", e.status())
            e, t = arm(BREACH, ACCEPT, RETURN, d=d)
            self.assertIsNone(tick(e, t, 4998.5, d))
            event = tick(e, t + 3, 4998.25, d)
            self.assertEqual((event.kind, event.side), ("retest", -d))
            self.assertEqual(event.level, SUPPORT)
            self.assertEqual(event.features["accepted"], 1)
            self.assertEqual(event.features["retest"], 1)
            self.assertEqual(event.stop, reflect(5000.5, d))
            self.assertEqual(event.target, reflect(4993.75, d))

    def test_failed_retest_reaching_wrong_side_invalidates(self):
        e, t = arm(BREACH, ACCEPT, RETURN)
        self.assertIsNone(tick(e, t, 4998.5))
        self.assertIsNone(tick(e, t + 3, 5000.5))
        self.assertIsNone(tick(e, t + 6, 4998.5))
        self.assertIsNone(tick(e, t + 9, 4998.25))
        self.assertEqual(e.counts["invalidated"], 1)

    def test_new_move_required_and_trigger_reset(self):
        e, t = arm(REJECTION)
        for dt, p in [(0, 5001.5), (1, 5001.75), (3, 5001.75), (6, 5001.5), (9, 5001.25)]:
            self.assertIsNone(tick(e, t + dt, p))
        self.assertIn("Armed", e.status())
        self.assertIsNone(tick(e, t + 12, 5001.5))
        self.assertIsNone(tick(e, t + 14, 5001.75))
        self.assertIsNone(tick(e, t + 15, 5001.75))
        self.assertEqual(tick(e, t + 18, 5002).s, t + 18)

    def test_confirmations_and_episode_expire(self):
        e, t = arm(REJECTION)
        for dt in range(0, 60, 3):
            self.assertIsNone(tick(e, t + dt, 5001.5))
        self.assertIsNone(tick(e, t + 60, 5001.75))
        self.assertEqual(e.counts["arm_expired"], 1)
        e, t = arm(*[(5000,) * 4] * 8)
        self.assertIsNone(tick(e, t, 5000.75))
        self.assertEqual(e.counts["episode_expired"], 1)

    def test_small_gap_kills_arm_large_gap_warms_again(self):
        for gap in (7, 10, 11, 30):
            e, t = arm(REJECTION)
            self.assertIsNone(tick(e, t, 5001.5))
            self.assertIsNone(tick(e, t + gap, 5001.75))
            if gap <= 10:
                self.assertEqual(e.counts["invalidated"], 1)
            else:
                self.assertIn("(0/20)", e.status())
                self.assertEqual(e.counts["gap"], 1)

    def test_only_complete_history_and_no_opposed_directions(self):
        e = Engine()
        for i in range(START, CONTACT):
            for delta in range(0, 60, 3):
                if i != START or delta >= 12:
                    tick(e, i * 60 + delta, NORMAL[delta // 15])
        candle(e, CONTACT, REJECTION)
        tick(e, (CONTACT + 1) * 60, 5001.5)
        self.assertEqual(e.counts["contact"], 0)
        e, t = arm((5001, 5002.5, 4999, 5001))
        self.assertIsNone(tick(e, t, 5003))
        self.assertEqual(e.counts["conflict"], 1)

    def test_risk_gate_and_major_obstacle(self):
        e, t = arm(REJECTION)
        self.assertIsNone(tick(e, t, 5001.5))
        self.assertIsNone(tick(e, t + 3, 5007))
        self.assertEqual(e.counts["extended"], 1)
        e, t = arm(REJECTION, start=CASH)
        self.assertIsNone(tick(e, t, 5001.5))
        self.assertIsNone(tick(e, t + 3, 5001.75))
        self.assertEqual(e.counts["room"], 1)
        # Leave room between 1.2R and 2R. Exclude the first evening
        # minute when freezing its opening range.
        e = Engine()
        candle(e, 0, (5025, 5000, 5002.25, 5001))
        candle(e, 1, (5001, 5006, 5000, 5001))
        for i in range(2, 20):
            candle(e, i, NORMAL)
        candle(e, 20, (5001, 5002, 5000.25, 5001))
        candle(e, 21, REJECTION)
        tick(e, 22 * 60, 5001.5)
        r = tick(e, 22 * 60 + 3, 5001.75)
        self.assertEqual(r.source, "opening_low")
        self.assertEqual(r.target, 5005.75)
        self.assertGreaterEqual(r.features["reward_risk"], 1.2)
        self.assertLess(r.features["reward_risk"], 2.0)

    def test_missing_peers_and_fresh_peer_moves(self):
        e, t = arm(REJECTION)
        tick(e, t, 5001.5)
        missing = tick(e, t + 3, 5001.75)
        for key in ("nq", "rty", "vix"):
            self.assertEqual(missing.features[key + "_stale"], 1)
            self.assertEqual(missing.features[key + "_move"], 0)
        e = Engine()
        for i in range(START, CONTACT + 1):
            bar = REJECTION if i == CONTACT else NORMAL
            for j in range(20):
                u = i * 60 + j * 3
                e.update(u, bar[j // 5], 15000 + j / 4, 2000 + j / 10, 20 - j / 100)
        e.update(t, 5001.5, 15006, 2002, 19.75)
        event = e.update(t + 3, 5001.75, 15007, 2002.2, 19.7)
        for key in ("nq", "rty", "vix"):
            self.assertEqual(event.features[key + "_stale"], 0)
            self.assertGreater(event.features[key + "_move"], 0)

    def test_invalid_prices_and_nonmonotone_clock(self):
        e = Engine()
        for s, p in [(-1, 5000), (1.1, 5000), (82800, 5000), (0, 5000.1), (0, math.nan)]:
            with self.assertRaises(ValueError):
                tick(e, s, p)
        tick(e, 10, 5000)
        for s in (9, 10):
            with self.assertRaises(ValueError):
                tick(e, s, 5000)


if __name__ == "__main__":
    unittest.main()
