"""Clock, direction and publication checks for V22 on generated ES tapes."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_events import events
    from quant.m22_context import FEATURES, KEY, _calendar, _rolling, _value, extend
    from tests.test_m12_swing import DAY, tape
    from tests.test_m13_signal import RETEST


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class DirectionalContext(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def test_truncated_price_and_bar_history_at_each_visit(self):
        # Warm up before 08:30. Continue through the cash open and early afternoon.
        rng = np.random.default_rng(2121)
        raw = tape(np.cumsum(rng.integers(-4, 5, 8000)) / 4, start=48000)
        labels = raw[:, 0] // 60
        bars = []
        for m in np.unique(labels):
            p = raw[labels == m, 1]
            bars.append([m, p[0], p.max(), p.min(), p[-1], m + 100])
        bars = np.array(bars)
        file = self.data / "m3bars" / (DAY + ".npy")
        file.parent.mkdir()
        np.save(file, bars)

        visits = events(DAY, raw, self.data)
        all_rows = extend(DAY, raw, visits, self.data)
        self.assertEqual(all_rows.columns.tolist(), KEY + FEATURES)
        self.assertTrue(all_rows[FEATURES].abs().le(4).all().all())
        self.assertTrue(all_rows.a_d.eq(visits.d).all())
        self.assertTrue(all_rows.a_level_d.eq(visits.level_d).all())
        self.assertTrue(all_rows.a_value_ok.any())
        self.assertEqual(set(all_rows.a_90m_ok), {0, 1})
        self.assertEqual(set(all_rows.a_pre_ok), {0, 1})
        self.assertEqual(set(all_rows.a_cash_ok), {0, 1})
        for cutoff in visits.s:
            np.save(file, bars[bars[:, 0] < (cutoff - 2) // 60])
            prefix = extend(DAY, raw[raw[:, 0] <= cutoff], visits[visits.s <= cutoff], self.data)
            pd.testing.assert_frame_equal(prefix, all_rows[all_rows.s <= cutoff], check_exact=True)

    def test_signed_features_reflect_and_range_features_do_not(self):
        path = np.cumsum(np.random.default_rng(2121).integers(-4, 5, 6000)) / 4
        frames = []
        for d in (1, -1):
            raw = tape(path, d, start=48000)
            visits = events(DAY, raw, self.data)
            frames.append(extend(DAY, raw, visits, self.data))
        up, down = frames
        self.assertTrue(up.a_pre_ok.any() and up.a_90m_ok.any())
        flip = [
            "a_d",
            "a_level_d",
            "a_30m_drift",
            "a_90m_drift",
            "a_30m_efficiency",
            "a_90m_efficiency",
            "a_30m_location",
            "a_90m_location",
            "a_value",
            "a_pressure",
            "a_pre_drift",
            "a_cash_drift",
            "a_cash_location",
        ]
        edges = ["a_pre_upper", "a_pre_lower"]
        stable = [k for k in FEATURES if k not in flip + edges]
        pd.testing.assert_frame_equal(up[KEY + stable], down[KEY + stable], check_exact=True)
        pd.testing.assert_frame_equal(up[flip], -down[flip], check_exact=True)
        np.testing.assert_array_equal(up[edges], -down[edges[::-1]])

    def test_calendar_release_opening_center_and_interruption(self):
        t = np.arange(52200, 55804)
        p = np.full(len(t), 100.0)
        p[1], p[2], p[-5], p[-1] = 102, 99, 101, 103
        start = np.zeros_like(t)
        i = np.arange(len(t) - 5, len(t))
        x = _calendar(t, p, start, i, np.ones(5))
        np.testing.assert_array_equal(x[:, 0], [0, 0, 0, 1, 1])
        np.testing.assert_array_equal(x[:, 6], [0, 1, 1, 1, 1])
        np.testing.assert_allclose(x[-1, 1:4], np.array([1, 4, 1]) / np.sqrt(60))
        np.testing.assert_array_equal(x[-1, 7:], [3, 1])
        start[300:] = 300
        x = _calendar(t, p, start, i, np.ones(5))
        self.assertFalse(x[:, :4].any())
        self.assertEqual(x[-1, 6], 1)
        start[-2:] = len(t) - 2
        x = _calendar(t, p, start, i, np.ones(5))
        self.assertEqual(x[-1, 4], 1)
        self.assertFalse(x[-1, 6:].any())

    def test_rolling_clock_direction_and_no_cross_gap_measurements(self):
        t = np.arange(0, 5401, 3)
        p = 100 + (t // 60) * 0.25
        i = np.array([599, 600, 1800])
        start = np.zeros_like(t)
        x = _rolling(t, p, start, i, np.ones(3), 30)
        self.assertFalse(x[0].any())
        self.assertAlmostEqual(x[1, 1], 7.5 / np.sqrt(30))
        np.testing.assert_array_equal(x[1:, [0, 2, 3, 5]], [[1, 1, 1, 0], [1, 1, 1, 0]])
        start[1000:] = 1000
        self.assertFalse(_rolling(t, p, start, i, np.ones(3), 90).any())
        self.assertTrue(_rolling(t, p, start, i, np.ones(3), 30)[-1, 0])

    def test_value_requires_thirty_released_matched_minutes(self):
        t, p = np.array([60, 1861, 1862]), np.array([100, 101, 101])
        i, atr, start = np.array([1, 2]), np.ones(2), np.zeros(3, dtype=int)
        matched = np.zeros((50, 5))
        matched[2:32] = [99, 101, 98, 101, 100]
        x = _value(t, p, start, i, atr, matched)
        self.assertFalse(x[0].any())
        np.testing.assert_allclose(x[1], [1, 1, 2 / 3])
        self.assertFalse(_value(t, p, np.ones_like(start), i, atr, matched).any())
        matched[20, 4] = 0
        self.assertFalse(_value(t, p, start, i, atr, matched).any())

    def test_key_integrity_order_and_malformed_evidence(self):
        raw = tape(RETEST)
        rows = events(DAY, raw, self.data).iloc[::-1]
        x = extend(DAY, raw, rows, self.data)
        pd.testing.assert_frame_equal(x[KEY], rows[KEY], check_exact=True)
        self.assertFalse(x.a_value_ok.any())
        self.assertFalse(x.a_30m_ok.any())
        self.assertFalse(x.a_90m_ok.any())
        self.assertEqual(
            extend(DAY, raw, rows.iloc[:0], self.data).columns.tolist(), KEY + FEATURES
        )
        for invalid in (
            pd.concat([rows, rows]),
            rows.assign(date="2024-01-02"),
            rows.assign(mark=0),
            rows.assign(s=rows.s + 1),
            rows.assign(current_atr=0),
            rows.assign(level_d=0),
            rows.assign(d=np.nan),
        ):
            with self.assertRaises(ValueError):
                extend(DAY, raw, invalid, self.data)
