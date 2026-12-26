"""Synthetic contacts, mirrored trade geometry and an independent path audit."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m6_exit import PLANS, replay
    from tools.m6_paths import single

PAUSE, CONTINUOUS = "2021-06-25", "2021-06-28"
S, REF = 57600, 5000.0


def sample(moves, *, times=None, i=0, s=S, day=CONTINUOUS, d=1, atr=1, delay=6):
    """Mirror each synthetic move about the contact's frozen reference."""
    if times is None:
        times = np.arange(0, len(moves) * 3, 3)
    t = s + np.asarray(times)
    p = REF + d * np.asarray(moves, dtype=float)
    return replay(day, t, p, i, REF - 0.25, REF + 0.25, REF, d, atr, delay)


@unittest.skipUnless(RESEARCH, "research extra")
class Signals(unittest.TestCase):
    def test_same_side_same_risk_same_touch_deadline(self):
        q = np.arange(215) % 2 * 0.25 - 1
        q[0] = 0
        q[9], q[12], q[200] = -1.25, 0.25, -1.0
        for d in (1, -1):
            for delay in (6, 12):
                out = sample(q, d=d, delay=delay)
                self.assertEqual(tuple(out), PLANS)
                for plan, at in (("touch", 0), ("delay", 30), ("reject", 21)):
                    r = out[plan]
                    self.assertEqual((r["side"], r["trigger_s"]), (-d, S + at))
                    self.assertEqual(r["entry_s"], S + at + delay)
                    self.assertEqual(r["entry"], REF + d * q[(at + delay) // 3])
                    self.assertEqual(r["stop"], r["entry"] + d * 3)
                    self.assertIsNone(r["target"])
                    self.assertEqual((r["exit_s"], r["reason"]), (S + 600, "time"))
                    self.assertEqual(r["gross"], -d * (REF - d - r["entry"]) * 5)
                for plan in ("sweep", "break", "retest"):
                    r = out[plan]
                    self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("skip", S + 21, 0))

    def test_delay_wait_and_latency_are_separate(self):
        t = [0, 5, 10, 19, 28, 37, 43, 49]
        q = [0, 0.25] * 4
        for latency in (6, 12):
            r = sample(q, times=t, delay=latency)["delay"]
            self.assertEqual((r["trigger_s"], r["entry_s"]), (S + 37, S + 37 + latency))
            self.assertEqual((r["reason"], r["gross"]), ("unresolved", None))

    def test_reject_requires_primary_and_acceptance_ends_sweep(self):
        r = sample([-0.25] + [-1] * 10)["reject"]
        self.assertEqual((r["trigger_s"], r["reason"], r["exit_s"]), (None, "skip", S + 21))
        out = sample([0] + [1] * 7 + [-1] * 10)
        self.assertEqual(out["break"]["trigger_s"], S + 21)
        self.assertEqual(out["sweep"]["reason"], "skip")
        self.assertEqual(out["sweep"]["exit_s"], S + 21)
        self.assertEqual(out["reject"]["trigger_s"], S + 42)
        self.assertEqual(out["retest"]["exit_s"], S + 42)

    def test_sweep_needs_strict_breach_then_strict_reclaim(self):
        self.assertIsNone(sample([0, 0.25, -0.5])["sweep"]["trigger_s"])
        self.assertIsNone(sample([0, 0.5, -0.25])["sweep"]["trigger_s"])
        # A fast reclaim enters before the slower rejection can confirm.
        q = [0, 0.5, 1.25, 0.5, -0.5, -0.25, -0.75, -5.25, -1, -2]
        for d in (1, -1):
            r = sample(q, d=d)["sweep"]
            self.assertEqual((r["side"], r["trigger_s"], r["entry_s"]), (-d, S + 12, S + 18))
            self.assertEqual((r["stop"], r["target"]), (REF + d * 1.5, REF - d * 5.25))
            self.assertEqual((r["target_trigger_s"], r["stop_trigger_s"]), (S + 21, None))
            self.assertEqual((r["exit_s"], r["reason"], r["gross"]), (S + 24, "target", 1.25))
            self.assertEqual(r, sample(q[:9], d=d)["sweep"])

    def test_structural_risk_cap_tick_rounding_and_invalid_fill(self):
        for d in (1, -1):
            q = [0, 6, -0.5, -0.5, -0.75, 2.5, 3.5]
            r = sample(q, atr=1.625, d=d)["sweep"]
            self.assertEqual((r["stop"], r["target"]), (REF + d * 2.5, REF - d * 5.75))
            self.assertEqual((r["stop_trigger_s"], r["exit_s"]), (S + 15, S + 18))
            self.assertEqual((r["reason"], r["gross"]), ("stop", -21.25))
            r = sample([0, 0.5, -0.5, 0.25, 1.25, 1], d=d)["sweep"]
            self.assertEqual((r["entry_s"], r["entry"]), (S + 12, REF + d * 1.25))
            self.assertEqual((r["stop"], r["stop_trigger_s"]), (REF + d * 0.75, S + 12))
            self.assertEqual((r["exit_s"], r["reason"], r["gross"]), (S + 15, "stop", 1.25))

    def test_break_trail_ratchets_and_order_survives_rebound(self):
        q = [0] + [1] * 9 + [4, 5, 2, 6, 3.25]
        for d in (1, -1):
            r = sample(q, d=d)["break"]
            self.assertEqual((r["side"], r["trigger_s"], r["entry_s"]), (d, S + 21, S + 27))
            self.assertEqual((r["stop"], r["target"]), (REF, REF + d * 10))
            self.assertEqual((r["stop_trigger_s"], r["exit_s"]), (S + 36, S + 39))
            self.assertEqual((r["reason"], r["gross"]), ("trail", 25))
            slow = sample(q, d=d, delay=12)["break"]
            self.assertEqual((slow["entry_s"], slow["stop"]), (S + 33, REF + d * 2))
            self.assertEqual((slow["stop_trigger_s"], slow["exit_s"]), (S + 36, S + 42))
            self.assertEqual((slow["reason"], slow["gross"]), ("stop", -8.75))

    def test_retest_needs_release_sampled_return_and_new_acceptance(self):
        q = [0] + [1] * 7 + [1.25, 0, -0.5] + [1] * 9 + [7, 5]
        for d in (1, -1):
            r = sample(q, d=d)["retest"]
            self.assertEqual((r["side"], r["trigger_s"], r["entry_s"]), (d, S + 51, S + 57))
            self.assertEqual((r["stop"], r["target"]), (REF - d * 0.75, REF + d * 7))
            self.assertEqual((r["target_trigger_s"], r["exit_s"]), (S + 60, S + 63))
            self.assertEqual((r["reason"], r["gross"]), ("target", 20))
            for j, replacement in ((8, 1), (9, -0.5)):
                path = q.copy()
                path[j] = replacement
                self.assertIsNone(sample(path, d=d)["retest"]["trigger_s"])

    def test_break_mark_can_itself_arm_a_retest(self):
        # The acceptance mark is the only mark one ATR beyond the far edge.
        q = [0] + [1] * 6 + [1.25, 0] + [1] * 10
        out = sample(q)
        self.assertEqual(out["break"]["trigger_s"], S + 21)
        self.assertEqual(out["retest"]["trigger_s"], S + 45)
        self.assertEqual(out["reject"]["exit_s"], S + 45)

    def test_boundaries_suppression_and_watch_expiry(self):
        q = np.arange(300) % 2 * 0.25
        for plan in PLANS[2:]:
            r = sample(q)[plan]
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("skip", S + 240, 0))
        q[1:] += 1
        out = sample(q)
        self.assertEqual(out["retest"]["exit_s"], S + 21 + 720)
        self.assertEqual(out["reject"]["exit_s"], S + 240)
        stale = sample([0] + [1] * 7, times=np.arange(0, 80, 10))
        self.assertEqual((stale["break"]["reason"], stale["break"]["exit_s"]), ("skip", S + 50))
        self.assertIsNone(stale["break"]["trigger_s"])
        # A hold completing on the boundary is eligible. One observation later is too late.
        q[1:74] -= 1
        self.assertEqual(sample(q)["break"]["trigger_s"], S + 240)
        q[74] = 0
        self.assertIsNone(sample(q)["break"]["trigger_s"])


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def test_stop_time_priority_and_pending_gap(self):
        t = np.arange(615)
        for latency in (6, 12):
            for at, reason in ((600 - latency // 2, "stop"), (599, "time"), (600, "time")):
                q = t % 2 * 0.25
                q[at:] = 3
                r = sample(q, times=t, delay=latency)["touch"]
                self.assertEqual(r["stop_trigger_s"], S + at if at < 600 else None)
                self.assertEqual((r["reason"], r["exit_s"]), (reason, S + 600))
        r = sample([0, 0, 3, 4], times=[0, 6, 9, 20])["touch"]
        self.assertEqual((r["stop_trigger_s"], r["exit_s"]), (S + 9, S + 20))
        self.assertEqual((r["reason"], r["gross"]), ("gap", -20))

    def test_gap_before_entry_or_after_target_and_timeout(self):
        for t, q in (([0, 11], [0, 1]), ([0, 6], [0, 25.25])):
            for r in sample(q, times=t).values():
                self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", S + t[1], 0))
                self.assertIsNone(r["entry_s"])
        r = sample([0, 0.5, -0.5, -0.5, -1, -5.5, 1], times=[0, 3, 6, 9, 12, 15, 26])["sweep"]
        self.assertEqual((r["target_trigger_s"], r["exit_s"]), (S + 15, S + 26))
        self.assertEqual((r["reason"], r["gross"]), ("gap", -10))
        out = sample([0, 0, 0.25], times=[0, 6, 301])
        self.assertEqual((out["delay"]["reason"], out["delay"]["exit_s"]), ("cancel", S + 301))
        self.assertEqual((out["reject"]["reason"], out["reject"]["exit_s"]), ("skip", S + 240))

    def test_stale_price_includes_precontact_age_and_waits_for_change(self):
        t = np.arange(-27, 636, 3)
        q = np.zeros(len(t))
        r = sample(q, times=t, i=9)["touch"]
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("unresolved", 82800, None))
        q[-1] = 0.25
        r = sample(q, times=t, i=9)["touch"]
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("gap", S + 633, -1.25))
        q[t == 156] = -0.5
        self.assertEqual(sample(q, times=t, i=9)["touch"]["exit_s"], S + 156)

    def test_no_fill_at_or_beyond_segment_end(self):
        for day, limit in ((PAUSE, 80100), (CONTINUOUS, 82800)):
            s = limit - 1845
            out = sample([0, 0, 1, 2], times=[0, 6, 1845, 2745], s=s, day=day)
            r = out["touch"]
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("unresolved", limit, None))
            self.assertIsNone(r["exit"])
            r = out["delay"]
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", limit, 0))
            with self.assertRaises(ValueError):
                sample([0], day=day, s=s + 1)

    def test_irregular_paths_match_independent_scalar_replay(self):
        rng = np.random.default_rng(601)
        for k in range(144):
            day = PAUSE if k % 3 else CONTINUOUS
            s = 78255 if k % 4 == 0 else S
            d = 1 if k % 8 < 4 else -1
            atr = rng.choice([0.5, 1, 1.625, 2.75]).item()
            t = s + np.r_[0, np.cumsum(rng.integers(1, 8, size=560))]
            q = np.r_[0, np.cumsum(rng.integers(-3, 4, size=560))] * 0.25
            if k % 3 == 0:
                # Include accepted breaks with a return, release on acceptance,
                # and a short-lived dip beyond the band preceding reacceptance.
                q[1:12], q[12:14], q[14:24] = 1.25, [0, -0.75], 1
            elif k % 3 == 1:
                q[1:4], q[4:20] = [1.25, 1.5, -0.5], -1
            if k % 5 == 0:
                t[rng.integers(1, 130) :] += 11
            if k % 7 == 0:
                q[39:135] = q[38]
            if k % 11 == 0:
                q[rng.integers(1, 130) :] += 48
            if k % 13 == 0:
                t = t[: rng.integers(1, 70)]
            p = REF + d * q[: len(t)]
            t.flags.writeable = p.flags.writeable = False
            band = (REF - 0.25, REF + 0.25, REF, d, atr)
            for delay in (6, 12):
                out = replay(day, t, p, 0, *band, delay)
                u, v = t.tolist(), p.tolist()
                for plan in PLANS:
                    oracle = single(day, u, v, 0, *band, plan, delay)
                    self.assertEqual(out[plan], oracle, (k, plan, delay))

    def test_invalid_inputs(self):
        for kw in (dict(d=0), dict(atr=10.01), dict(atr=0), dict(delay=7), dict(i=-1)):
            with self.assertRaises(ValueError):
                sample([0, 0], **kw)
        for mark in (0.75, 0.1, float("nan")):
            with self.assertRaises(ValueError):
                sample([mark])


if __name__ == "__main__":
    unittest.main()
