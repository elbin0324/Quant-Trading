"""Price, clock and information boundaries on generated ES observation histories."""

import unittest
from collections import Counter
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m12_context
    from quant.m13_signal import FEATURES, GEOMETRY, KEY, events, screen
    from tests.test_m12_swing import DAY, tape

TOUCH = [0, 4, 1, 3.75]
BREAK = TOUCH + [4.5, 5.5]
RETEST = BREAK + [6.5, 4.25]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class StructuralSignals(unittest.TestCase):
    def test_reflection_and_timing_of_opposite_side_test(self):
        for final, reaction, rule in ((5.5, "hold", 1), (2.5, "fail", -1)):
            up, down = (events(DAY, tape(RETEST + [final], d)) for d in (1, -1))
            self.assertEqual(up.kind.tolist(), ["break", reaction])
            self.assertEqual(up.stage.tolist(), [1, 2])
            self.assertEqual(up.s.tolist(), [1269, 1269])
            self.assertEqual(up.visit_s.tolist(), [1269, 1281])
            self.assertEqual(up.base_trigger.tolist(), [1275, 1275])
            self.assertEqual(up.trigger.tolist(), [1275, 1284])
            self.assertEqual(up.rule.tolist(), [1, rule])
            self.assertEqual(down.rule.tolist(), [-1, -rule])
            self.assertEqual(up.g_wait_seconds.tolist(), [6, 3])
            self.assertEqual(up.e_retest_extension.tolist(), [0, 5])
            self.assertEqual(up.e_retest_seconds.tolist(), [0, 6])
            cols = [k for k in GEOMETRY if k != "d"]
            pd.testing.assert_frame_equal(up[cols], down[cols], check_exact=True)

    def test_strict_sweep_boundary_and_near_miss(self):
        for high, kind, reached in ((3.75, "reject", 0), (4.25, "reject", 1), (4.5, "sweep", 1)):
            row = events(DAY, tape(TOUCH + [high, 2.5])).iloc[0]
            self.assertEqual((row.kind, row.rule, row.e_center), (kind, -1, reached))
            self.assertEqual((row.atr, row.band, row.excursion), (0.5, 0.25, 3))
            self.assertEqual((row.origin_s, row.pivot_s, row.turn_s), (1260, 1263, 1266))
        for path in ([0, 4, 1.25, 4, 2.5], [0, 4, 1, 3.5, 2.5]):
            self.assertTrue(events(DAY, tape(path)).empty)

    def test_round_up_and_first_observation_through_an_odd_number_of_ticks(self):
        raw = tape([0, 5, 1, 4.5, 3.5, 3.25], width=0.75)
        raw[:60:2, 1] = 5000.5
        row = events(DAY, raw).iloc[0]
        self.assertGreater(row.atr, 0.75)
        self.assertLess(row.atr, 0.8125)
        self.assertEqual((row.band, row.excursion, row.trigger), (0.5, 3.25, 1275))

    def test_jumps_are_observed_reactions_even_at_visit_time(self):
        rows = events(DAY, tape([0, 4, 1, 5.5, 2.5]))
        self.assertEqual(rows.kind.tolist(), ["break", "fail"])
        self.assertEqual(rows.e_instant.tolist(), [1, 1])
        self.assertEqual(rows.e_retest_through.tolist(), [0, 1])
        self.assertEqual(rows.g_peak.tolist(), [3, -3])
        self.assertEqual(rows.g_band_share.tolist(), [0, 0])
        self.assertTrue(np.isfinite(rows[list(GEOMETRY)].to_numpy()).all())

    def test_old_pivot_and_slow_decision_keep_original_scale(self):
        path = [0, 6, 2] + [3, 3.5] * 310 + [5.5] + [5, 6.5] * 210 + [8, 6, 8]
        rows = events(DAY, tape(path, width=1))
        self.assertEqual(rows.kind.tolist(), ["break", "hold"])
        first = rows.iloc[0]
        self.assertGreater(first.s - first.pivot_s, 1800)
        self.assertGreater(first.trigger - first.s, 1200)
        self.assertEqual((first.atr, first.current_atr, first.excursion), (1, 1.5, 4))
        self.assertEqual((first.e_trend_30m_ok, first.e_trend_90m_ok), (1, 0))

    def test_unresolved_and_absent_visits_never_trigger_by_timeout(self):
        for path, label, count in (
            (TOUCH + [4, 4.25] * 110, "primary_pending", 0),
            (BREAK + [4.5, 5] * 110, "retest_absent", 1),
            (RETEST + [4, 4.25] * 110, "retest_pending", 1),
        ):
            audit = Counter()
            rows = events(DAY, tape(path), audit=audit)
            self.assertEqual((audit["contacts"], audit[label], len(rows)), (1, 1, count))

    def test_truncation_gap_jump_and_stale_feed_preserve_earlier_break(self):
        expected = events(DAY, tape(BREAK))
        gap = tape(RETEST + [5.5])
        gap[-1, 0] += 8
        for raw in (tape(RETEST), gap, tape(RETEST + [40]), tape(RETEST + [4] * 61 + [5.5])):
            pd.testing.assert_frame_equal(expected, events(DAY, raw), check_exact=True)
        start_gap = tape(BREAK)
        start_gap[-3:, 0] += 8
        self.assertTrue(events(DAY, start_gap).empty)

    def test_simultaneous_episodes_survive_newly_confirmed_extremes(self):
        raw = tape(TOUCH + [5.5, 8, 5, 7.75, 8, 12.5, 9.5, 7, 4.25, 2.5])
        audit = Counter()
        rows = events(DAY, raw, audit=audit)
        self.assertFalse(rows.duplicated(list(KEY)).any())
        self.assertEqual(audit["simultaneous"], 1)
        self.assertEqual(rows.trigger.tolist()[-2:], [1299, 1299])
        self.assertEqual(rows.kind.tolist()[-2:], ["fail", "break"])
        self.assertEqual(rows.level.tolist()[-2:], [5004, 5005])

    def test_execution_runway_applies_at_each_confirmation(self):
        for day, end in ((DAY, 82800), ("2020-03-03", 80100)):
            raw = tape(RETEST + [5.5], start=end - 3060)
            audit = Counter()
            row = events(day, raw, audit=audit).iloc[0]
            self.assertEqual(row.trigger, end - 1845)
            self.assertAlmostEqual(row.e_runway, 1815 / 7200)
            self.assertEqual(audit["retest_late"], 1)
            raw[-4:, 0] += 1
            self.assertTrue(events(day, raw, audit=audit).empty)
            self.assertEqual(audit["primary_late"], 1)

    def test_quality_uses_the_episode_prefix(self):
        raw = tape(RETEST + [5.5])
        rows = events(DAY, raw)
        for bad, remaining in ((1269, 0), (1275, 0), (1281, 1), (1284, 1), (0, 2)):

            def assess(day, tape, indices, *, seconds):
                self.assertTrue(seconds)
                ok = tape[indices, 0] != bad
                return pd.DataFrame(dict(ok=ok, quality=np.where(ok, "aligned", "divergent")))

            with patch("quant.m13_signal.m5_quality.assess", assess):
                got = screen(DAY, raw, rows, seconds=True)
            self.assertEqual(len(got), remaining)
            self.assertTrue(got.quality.eq("aligned").all())

    def test_prefix_invariance_including_decision_context(self):
        rng = np.random.default_rng(13001)
        raw = tape(np.cumsum(rng.integers(-4, 5, 5200)) / 4)

        def build(observed):
            e = events(DAY, observed)
            x = m12_context.features(DAY, observed, e, None, [])
            return pd.concat([e, x], axis=1)

        full = build(raw)
        self.assertGreater(len(full), 6)
        self.assertTrue(np.isfinite(full[list(FEATURES)].to_numpy()).all())
        for cutoff in full.trigger.unique():
            before = build(raw[raw[:, 0] <= cutoff])
            expected = full.loc[full.trigger <= cutoff].reset_index(drop=True)
            pd.testing.assert_frame_equal(before, expected, check_exact=True)

    def test_input_contract(self):
        raw = tape(TOUCH)
        for n in (0, 1, 399):
            self.assertTrue(events(DAY, raw[:n]).empty)
        with self.assertRaises(ValueError):
            events(DAY, raw[:, :2])
        for col, value in ((0, 1266), (0, 1269.5), (0, 82800), (1, np.nan), (1, 5000.1)):
            q = raw.copy()
            q[-1, col] = value
            with self.assertRaises(ValueError):
                events(DAY, q)
