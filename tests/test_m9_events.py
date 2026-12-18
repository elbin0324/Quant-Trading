"""Causal ES setup clocks on controlled tapes, independent of any fill or payoff."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m6_exit import _watch
    from quant.m9_events import ORIGINAL, clocks
    from tools.m9_events import daily

DAY = "2024-04-01"
S = 10_000
BASE = 5_000
LO, HI = BASE - 0.5, BASE + 0.5


def sample(offsets, times=None, start=S, d=1):
    seconds = np.arange(len(offsets)) * 3 if times is None else np.asarray(times)
    return start + seconds, BASE + d * np.asarray(offsets, float)


def replay(offsets, times=None, start=S, d=1):
    t, p = sample(offsets, times, start, d)
    return list(clocks(DAY, t, p, 0, LO, HI, BASE, d, 1))


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Reactions(unittest.TestCase):
    def test_new_acceptance_requires_sustained_rejection_on_either_side(self):
        for d in (-1, 1):
            path = [0, 0.75] + [-1] * 7 + [1] * 7 + [-1] * 7
            sweep, reject, failed = replay(path, d=d)
            self.assertEqual(
                [e["plan"] for e in (sweep, reject, failed)], ["sweep", "reject", "fail_reject"]
            )
            self.assertTrue(sweep["sweep"])
            self.assertFalse(reject["sweep"])
            self.assertEqual(sweep["family"], reject["family"])
            self.assertEqual(reject["family"], "rejection")
            self.assertEqual([e["side"] for e in (sweep, reject, failed)], [-d, -d, d])
            self.assertEqual(failed["parent_trigger"], reject["trigger"])
            self.assertEqual(failed["parent_plan"], "reject")
            self.assertEqual(failed["r_parent_age"], 21)
            self.assertEqual(failed["r_parent_excursion"], 0.5)
            self.assertEqual(failed["trigger"], S + 45)
            self.assertEqual(replay(path[:9], d=d), [sweep, reject])

        # The fast sweep alone cannot turn a later direct break into a failure.
        sweep, direct = replay([0, 0.75, -0.75] + [1] * 7)
        self.assertEqual((sweep["family"], direct["family"]), ("rejection", "break"))
        self.assertEqual(direct["parent_trigger"], 0)

    def test_failed_break_gets_one_identity_and_never_rearms(self):
        for d in (-1, 1):
            path = [0] + [1.5] * 7
            direct, early = replay(path + [-1] * 7 + [1] * 7, d=d)
            self.assertEqual(early["plan"], "reject")
            direct2, late = replay(path + [0, 0.25] * 38 + [-1] * 7, d=d)
            self.assertEqual(late["plan"], "fail_break")
            self.assertEqual(direct, direct2)
            for reversal in (early, late):
                self.assertEqual(reversal["family"], "fail_break")
                self.assertEqual(reversal["parent_trigger"], direct["trigger"])
                self.assertTrue(reversal["parent_submitted"])
                self.assertEqual(reversal["side"], -d)
                self.assertEqual(reversal["r_parent_excursion"], 1)

    def test_retest_requires_release_and_sampled_return_then_ends_watch(self):
        for edge in (0.5, 0, -0.5):
            path = [0] + [1.5] * 7 + [edge] + [1] * 7 + [-1] * 7
            accepted, retest = replay(path)
            self.assertEqual(retest["family"], "retest")
            self.assertEqual(retest["parent_trigger"], accepted["trigger"])
            self.assertEqual(retest["trigger"], S + 45)
        self.assertEqual(len(replay([0] + [1] * 7 + [0] + [1] * 7)), 1)
        self.assertEqual(len(replay([0] + [1.5] * 7 + [-0.75] + [1] * 7)), 1)

    def test_reset_on_band_edge_requires_both_count_and_elapsed_time(self):
        path = [0] + [-1] * 7 + [1] * 4 + [0.5] + [1] * 5
        times = [i * 3 for i in range(8)] + [21 + 6 * j for j in range(1, 11)]
        self.assertEqual(len(replay(path[:-1], times[:-1])), 1)
        self.assertEqual(replay(path, times)[1]["trigger"], S + 81)
        self.assertEqual(len(replay([0] + [-1] * 7 + [1] * 6)), 1)
        self.assertEqual(len(replay([0] + [-1] * 7 + [0.75] * 12)), 1)
        self.assertEqual(len(replay([0] + [-1] * 7 + [2.5] * 7 + [1] * 7)), 1)
        self.assertEqual(len(replay([0] + [-1] * 7 + [2.25] * 7)), 2)

    def test_secondary_expiry_and_session_buffer_are_inclusive(self):
        for first, second in [(-1, 1), (1, -1)]:
            p = [0] + [first] * 7 + [0, 0.25] * 116 + [0] + [second] * 7
            self.assertEqual(replay(p)[1]["r_parent_age"], 720)
            self.assertEqual(len(replay(p[:8] + [0] + p[8:])), 1)
            q = [0] + [first] * 7 + [second] * 7
            self.assertEqual(len(replay(q, start=82800 - 1845 - 42)), 2)
            self.assertEqual(len(replay(q, start=82800 - 1845 - 41)), 1)

    def test_interruptions_and_unchanged_marks_cannot_create_new_failures(self):
        for first, second in [(-1, 1), (1, -1)]:
            prefix = [0] + [first] * 7
            times = [i * 3 for i in range(8)] + [32 + j * 3 for j in range(7)]
            self.assertEqual(len(replay(prefix + [second] * 7, times)), 1)
            self.assertEqual(len(replay(prefix + [35] + [second] * 7)), 1)
            self.assertEqual(len(replay(prefix + [0] * 61 + [second] * 7)), 1)
            times = [i * 3 for i in range(8)] + [29 + j * 8 for j in range(5)]
            self.assertEqual(len(replay(prefix + [second] * 5, times)), 1)

    def test_stale_internal_break_can_still_explain_a_legacy_trigger(self):
        times = list(range(0, 41, 8)) + list(range(43, 62, 3))
        (event,) = replay([0] + [1.5] * 5 + [-1] * 7, times)
        self.assertEqual(event["parent_trigger"], S + 40)
        self.assertFalse(event["parent_submitted"])
        self.assertEqual((event["plan"], event["family"]), ("reject", "fail_break"))

    def test_original_clocks_match_legacy_machine(self):
        rng = np.random.default_rng(42)
        for _ in range(80):
            steps = np.r_[0, rng.integers(-2, 3, size=320)]
            offsets = np.cumsum(steps) / 4
            t, p = sample(offsets)
            signals, _ = _watch(t, p, LO, HI, BASE, 1, 1, S, 82800)
            expected = {k: s for k, (s, _) in signals.items() if k in ORIGINAL}
            detected = {e["plan"]: e["trigger"] for e in replay(offsets) if e["plan"] in ORIGINAL}
            self.assertEqual(detected, expected)

    def test_features_and_counts_invariant_to_future_prices_and_observations(self):
        def panel(offsets):
            t, p = sample(offsets)
            tape = np.column_stack((t, p, p * 3, p / 2, p / 200, t % 19))
            contacts = pd.DataFrame(
                [
                    dict(
                        date=DAY,
                        s=S,
                        mark=BASE,
                        level="test",
                        quality="test",
                        x_votes=5,
                        lo=LO,
                        hi=HI,
                        price=BASE,
                        d=1,
                        atr=1,
                    )
                ]
            )
            return daily(DAY, tape, contacts, {"m_known": 1.0}, BASE - 3)

        prefix = [0] + [-1] * 7
        full = panel(prefix + [1] * 7)
        self.assertEqual(full.z_recent.tolist(), [1, 2])
        self.assertEqual(full.r_seconds.tolist(), [21, 42])
        self.assertEqual(full.m_from_prior.tolist(), [2, 4])
        self.assertEqual(full.z_plan_fail_reject.tolist(), [0, 1])
        self.assertEqual(full.z_pts.tolist(), [6, 6])
        self.assertEqual(full.x_votes.tolist(), [5, 5])
        self.assertEqual(full.trigger_mark.tolist(), [BASE - 1, BASE + 1])
        pd.testing.assert_frame_equal(full.iloc[:1], panel(prefix), check_exact=True)
        pd.testing.assert_frame_equal(
            full.iloc[:1], panel(prefix + [-2, -3] * 300), check_exact=True
        )

    def test_invalid_contacts(self):
        t, p = sample([0, 0.5])
        for lo, d, atr in [(BASE + 0.25, 1, 1), (LO, 0, 1), (LO, 1, np.nan)]:
            with self.assertRaises(ValueError):
                list(clocks(DAY, t, p, 0, lo, HI, BASE, d, atr))
