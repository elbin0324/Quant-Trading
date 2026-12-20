"""One-shot management under delayed, interrupted and partially committed orders."""

import tempfile
import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import pandas as pd

    from quant.m21_paths import MANAGEMENT
    from quant.m24_paths import FEATURES, KEY, apply, reviews
    from tests.test_m23_latency import BASE, S, sample


def fixture(folder, v, side=1, **kwargs):
    e, p, _, trace = sample(folder, side, observations=v, **kwargs)
    r = reviews(e.assign(kind="open"), p, trace)
    a = r[[*KEY, "eligible"]].assign(flatten=r.eligible.astype(int))
    return p, r, a


@unittest.skipUnless(RESEARCH, "research extra")
class Review(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name

    def test_prefix_and_intervention_both_directions_and_delays(self):
        prefix = {6: 2, 12: 3, 30: -4, 45: 1, 54: 8, 60: 7}
        for side in (-1, 1):
            p, r, a = fixture(self.folder, prefix | {63: 25, 66: 12, 69: 38, 72: -9}, side)
            _, changed, _ = fixture(self.folder, prefix | {63: -16, 66: -9, 72: 4}, side)
            pd.testing.assert_frame_equal(r[FEATURES], changed[FEATURES])
            self.assertTrue(r.eligible.all())
            self.assertTrue(r.review_s.eq(S + 60).all())
            self.assertTrue(r.review_mark.eq(BASE + 7 * side).all())
            self.assertEqual(r.fill_slip.tolist(), [2 / 12, 3 / 12])
            self.assertEqual(r.move.tolist(), [7 / 12, 7 / 12])
            self.assertEqual(r.mae.tolist(), [6 / 12, 7 / 12])
            self.assertEqual(r.mfe.tolist(), [6 / 12, 5 / 12])
            self.assertEqual(r.giveback.tolist(), [1 / 12, 1 / 12])
            self.assertEqual(r.recent.tolist(), [6 / 12, 6 / 12])
            self.assertEqual(r.flat_exit_s.tolist(), [S + 66, S + 72])
            self.assertEqual(r.flat_gross.tolist(), [10 * 125, -12 * 125])
            self.assertTrue(r.gain.eq((r.hold_net - r.flat_net) / 100).all())
            edited = apply(p, r.iloc[::-1], a)
            pd.testing.assert_frame_equal(
                p.filter(regex="^static_"), edited.filter(regex="^static_")
            )
            pd.testing.assert_frame_equal(p[p.side != side], edited[edited.side != side])
            selected = edited[edited.side == side]
            self.assertTrue(selected[["touch_s", *MANAGEMENT]].isna().all().all())
            self.assertTrue(selected.trail_reason.eq("review").all())
            self.assertTrue(selected.early_reason.eq("review").all())
            self.assertEqual(selected.trail_floor.tolist(), [-12, -12])
            self.assertEqual(selected.trail_net.tolist(), r.flat_net.tolist())
            pd.testing.assert_frame_equal(p, apply(p, r, a.assign(flatten=0)))

    def test_live_early_profit_leg_and_equal_time_trigger_are_preserved(self):
        for at in (42, 57, 60):
            v = {i: 15 for i in range(at, 61, 3)}
            p, r, a = fixture(self.folder, v | {63: 6, 66: -8, 69: 4, 72: 1})
            self.assertTrue(r.eligible.all())
            self.assertTrue(r.at_r.eq(1).all())
            edited = apply(p, r, a)
            pd.testing.assert_frame_equal(edited.filter(regex="^early_"), p.filter(regex="^early_"))
            selected = edited[edited.side == 1]
            self.assertTrue(selected.touch_s.eq(S + at).all())
            self.assertTrue(selected.trail_floor.eq(6).all())
            self.assertEqual(selected.trail_exit_s.tolist(), [S + 66, S + 72])

    def test_prior_or_simultaneous_protective_order_has_priority(self):
        for v in ({57: -15}, {60: -12}, {60: 36}, {57: 21, 60: 12}):
            p, r, a = fixture(self.folder, v)
            self.assertFalse(r.eligible.any())
            self.assertTrue(r[FEATURES + ["gain", "review_s"]].isna().all().all())
            self.assertTrue(r.hold_net.eq(r.flat_net).all())
            pd.testing.assert_frame_equal(p, apply(p, r, a))
            with self.assertRaises(ValueError):
                apply(p, r, a.assign(flatten=1))

    def test_actual_fill_can_change_review_access(self):
        p, r, a = fixture(self.folder, {6: 8, 12: 0, 60: -6, 66: 2, 72: 3})
        self.assertEqual(r.eligible.tolist(), [False, True])
        selected = apply(p, r, a)
        self.assertEqual(
            selected.loc[selected.side == 1, "trail_reason"].tolist(), ["stop", "review"]
        )

    def test_review_uses_first_actual_print_and_prior_continuity_only(self):
        p, r, a = fixture(self.folder, {63: 5}, skip=(60,))
        self.assertTrue(r.review_s.eq(S + 63).all())
        self.assertEqual(r.flat_exit_s.tolist(), [S + 69, S + 75])
        p, r, a = fixture(self.folder, {}, skip=(54, 57, 60, 63))
        self.assertFalse(r.eligible.any())
        p, r, a = fixture(self.folder, {60: 5}, skip=(63, 66, 69, 72))
        self.assertTrue(r.eligible.all())
        self.assertEqual(r.flat_reason.tolist(), ["gap", "gap"])
        self.assertEqual(r.flat_due_s.tolist(), [S + 66, S + 72])
        self.assertTrue(r.flat_exit_s.eq(S + 75).all())
        p, r, a = fixture(self.folder, {60: 5}, end=60)
        self.assertTrue(r.eligible.all())
        self.assertTrue(r[["gain", "flat_net", "hold_net"]].isna().all().all())
        selected = apply(p, r, a)
        self.assertTrue(selected.trail_reason.eq("unresolved").all())
        self.assertTrue(selected.trail_exit_s.isna().all())

    def test_reject_actions_with_stale_keys_and_mismatched_clocks(self):
        p, r, a = fixture(self.folder, {})
        for broken in [
            a.iloc[:1],
            a.assign(eligible=False),
            a.assign(flatten=2),
            a.assign(s=S + 1),
        ]:
            with self.assertRaises(ValueError):
                apply(p, r, broken)
        for broken in [
            r.assign(flat_due_s=S + 60),
            r.assign(review_s=S + 59),
            r.assign(review_s=S + 70),
        ]:
            with self.assertRaises(ValueError):
                apply(p, broken, a)
