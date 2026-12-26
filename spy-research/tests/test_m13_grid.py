"""Timing and cross-market checks for the historical direction prior."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m13_grid import FEATURES, observations

DAY = "2024-04-01"


def tape():
    t = np.arange(60, 14401, 3)
    step = np.arange(len(t)) % 2
    es = 5000 + 0.25 * (step + t // 720)
    nq = 15000 + 0.25 * (step + t // 30)
    rty = 2000 + 0.1 * (step + t // 60)
    return np.column_stack([t, es, nq, rty, np.full(len(t), np.nan)])


def approve(day, raw, indices):
    return pd.DataFrame({"ok": raw[indices, 0] != 3600})


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class MarketInputs(unittest.TestCase):
    @patch("quant.m13_grid.m5_quality.assess", approve)
    def test_first_sample_only_and_unique_event_clock(self):
        raw = tape()
        raw = raw[raw[:, 0] != 1800]
        grid, event = observations(DAY, raw, [1803, 1803, 3603])
        self.assertEqual(grid.trigger.tolist(), [1803, *range(5400, 14401, 1800)])
        self.assertEqual(event.trigger.tolist(), [1803, 3603])
        self.assertEqual(event.columns.tolist(), ["date", "trigger", *FEATURES])
        self.assertEqual(grid.current_atr.iloc[0], 0.5)
        self.assertEqual(grid.mark.iloc[0], raw[raw[:, 0] == 1803, 1][0])
        cols = list(FEATURES)
        np.testing.assert_array_equal(grid[cols].iloc[0], event[cols].iloc[0])
        self.assertEqual((event.p_z60[0], event.p_z180[0]), (0, 0))

    @patch("quant.m13_grid.m5_quality.assess", approve)
    def test_grid_respects_pause_and_disruption(self):
        raw = tape()
        raw[:, 0] += 68400
        raw = raw[raw[:, 0] < 82800]
        old, _ = observations("2021-06-25", raw)
        new, _ = observations("2021-06-28", raw)
        self.assertEqual((old.trigger.max(), new.trigger.max()), (77400, 79200))
        raw = raw[(raw[:, 0] < 79000) | (raw[:, 0] > 79015)]
        disrupted, _ = observations("2021-06-28", raw)
        self.assertEqual(disrupted.trigger.max(), 77400)

    def test_exact_lookbacks_and_volatility_interactions(self):
        raw = tape()
        s = 14001
        _, rows = observations(DAY, raw, [s], train=False)
        q = rows.iloc[0]
        now, recent, middle, old = raw[raw[:, 0].searchsorted(s - np.array([0, 300, 3600, 10800]))]
        delta = now[1] - recent[1]
        peer = recent[1] * ((now[2:4] / recent[2:4]).mean() - 1)
        phase = 2 * np.pi * s / 86400
        self.assertAlmostEqual(q.p_sin, np.sin(phase))
        self.assertAlmostEqual(q.p_cos2, np.cos(2 * phase))
        self.assertAlmostEqual(q.p_local, delta / (0.5 * np.sqrt(5)))
        self.assertAlmostEqual(q.p_gap, (peer - delta) / (0.5 * np.sqrt(5)))
        self.assertAlmostEqual(q.p_z60, (recent[1] - middle[1]) / (0.5 * np.sqrt(55)))
        self.assertAlmostEqual(q.p_z180, (recent[1] - old[1]) / (0.5 * np.sqrt(175)))
        self.assertEqual((q.p_v, q.p_v60, q.p_v180), (-1, -q.p_z60, -q.p_z180))
        raw[raw[:, 0] == s, 1] += 15
        _, shock = observations(DAY, raw, [s], train=False)
        self.assertEqual((shock.p_local[0], shock.p_gap[0]), (4, -4))
        self.assertEqual((shock.p_z60[0], shock.p_z180[0]), (q.p_z60, q.p_z180))

    def test_peer_needs_both_endpoints_both_markets_and_continuity(self):
        raw = tape()
        _, base = observations(DAY, raw, [14400], train=False)
        self.assertNotEqual(base.p_gap[0], 0)
        for col in (2, 3):
            for where, ending in ((-1, -1), (-101, -101), (-80, -80), (-11, None), (-111, -100)):
                modified = raw.copy()
                if where == ending:
                    modified[where, col] = np.nan if where != -80 else 8000
                else:
                    modified[where:ending, col] = raw[where, col]
                _, got = observations(DAY, modified, [14400], train=False)
                self.assertEqual(got.p_gap[0], 0)
                self.assertEqual(got.p_local[0], base.p_local[0])

    @patch("quant.m13_grid.m5_quality.assess", approve)
    def test_prefix_and_training_clock_independence(self):
        raw = tape()
        ts = [1803, 5400, 8001, 11100, 13218]
        _, all_rows = observations(DAY, raw, ts)
        for j, clock in enumerate(ts):
            history = raw[raw[:, 0] <= clock]
            grid, decision = observations(DAY, history, [clock], train=False)
            self.assertTrue(grid.empty)
            expected = all_rows.iloc[[j]].reset_index(drop=True)
            pd.testing.assert_frame_equal(decision, expected, check_exact=True)

    def test_missing_or_unready_clocks_fail(self):
        raw = tape()
        for trigger in (99, 5000, 14401):
            with self.assertRaises(ValueError):
                observations(DAY, raw, [trigger], train=False)
