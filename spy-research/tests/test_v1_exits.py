"""Synthetic SPY paths only. No archive, return history or broker required."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant.v1_exits import MISSING, STOP, TARGET, TIME, mark_exits


def flat(n=40):
    return np.tile([100.0, 100, 100, 100, 1000], (n, 1))


def mirrored(bars):
    short = bars.copy()
    short[:, :4] = 200 - bars[:, [0, 2, 1, 3]]
    return [(1, bars), (-1, short)]


@unittest.skipUnless(RESEARCH, "requires the research extra")
class ExitTest(unittest.TestCase):
    def test_exclusive_cutoff_wait_and_broadcasting_at_both_ends_of_grid(self):
        bars = flat(390)
        t = np.array([35, 375])[:, None]
        bars[[35, 375], 1:3] = [120, 80]  # Both barriers during the wait.
        bars[[36, 376], :4] = 100.0123
        bars[[37, 377], :4] = 100.0256
        widths = [[5, 12, np.inf], [7, 15, np.inf]]
        for delay, price in [(1, 100.0123), (2, 100.0256)]:
            m = mark_exits(bars, t, [1, -1, 1], widths, widths, [3, 8, 5], delay=delay)
            self.assertEqual(m.reason.shape, (2, 3))
            self.assertTrue(m.valid.all())
            np.testing.assert_array_equal(m.entry_at, np.tile(t + delay, (1, 3)))
            np.testing.assert_array_equal(m.exit_at, t + delay + [3, 8, 5])
            np.testing.assert_array_equal(m.entry_px, price)
            np.testing.assert_array_equal(m.exit_px, 100)
            np.testing.assert_array_equal(m.reason, TIME)
            self.assertFalse(m.intrabar.any() or m.both.any())

    def test_entry_bar_stop_touch_and_cent_penetration_from_subcent_open(self):
        for high, low, reason, both, move in [
            (100.1123, 99.9623, STOP, False, -0.05),  # A target touch is insufficient.
            (100.1222, 99.9624, TIME, False, -0.0123),
            (100.1223, 99.9624, TARGET, False, 0.10),
            (100.1223, 99.9623, STOP, True, -0.05),
        ]:
            bars = flat()
            bars[36] = [100.0123, high, low, 100.0123, 1000]
            for side, path in mirrored(bars):
                with self.subTest(side=side, high=high, low=low):
                    m = mark_exits(path, 35, side, 5, 10, 3)
                    self.assertEqual((m.reason, m.both, m.intrabar), (reason, both, reason != TIME))
                    self.assertEqual(m.exit_at, 39 if reason == TIME else 36)
                    self.assertAlmostEqual(m.exit_px, m.entry_px + side * move)
                    expected = m.entry_px + side * 0.10 if both else m.exit_px
                    self.assertAlmostEqual(m.favorable_px, expected)

    def test_opening_priority_over_range_and_expiry_on_both_sides(self):
        for opening, reason, price in [
            (99.80, STOP, 99.80),  # Stop gap carries all the overshoot.
            (99.95, STOP, 99.95),
            (100.11, TARGET, 100.10),
            (100.50, TARGET, 100.10),  # No favorable price improvement.
        ]:
            bars = flat()
            bars[37] = [opening, 101, 99, 100, 1000]
            for side, path in mirrored(bars):
                with self.subTest(side=side, opening=opening):
                    m = mark_exits(path, 35, side, 5, 10, [1, 3])
                    np.testing.assert_array_equal(m.exit_at, 37)
                    np.testing.assert_array_equal(m.reason, reason)
                    np.testing.assert_allclose(m.exit_px, 100 + side * (price - 100))
                    np.testing.assert_array_equal(m.favorable_px, m.exit_px)
                    self.assertFalse(m.intrabar.any() or m.both.any())

    def test_time_exit_uses_open_only_and_each_barrier_can_be_disabled(self):
        bars = flat()
        bars[37] = [100.10, 101, 99, 100.50, 1000]
        bars[38] = [99.80, 100, 99, 100, 1000]
        m = mark_exits(
            bars, 35, 1, [5, 5, np.inf, 5, np.inf], [10, 10, 10, np.inf, np.inf], [1, 2, 2, 2, 2]
        )
        np.testing.assert_array_equal(m.reason, [TIME, STOP, TARGET, STOP, TIME])
        np.testing.assert_array_equal(m.exit_at, [37, 37, 37, 37, 38])
        np.testing.assert_allclose(m.exit_px, [100.10, 99.95, 100.10, 99.95, 99.80])
        np.testing.assert_array_equal(m.both, [False, True, False, False, False])
        np.testing.assert_array_equal(m.intrabar, [False, True, True, True, False])

    def test_subcent_gap_at_expiry_cannot_improve_the_target(self):
        bars = flat()
        bars[37, :4] = 100.105
        for side, path in mirrored(bars):
            m = mark_exits(path, 35, side, 5, [10, np.inf, 10], [1, 1, 2])
            np.testing.assert_array_equal(m.reason, TIME)
            np.testing.assert_allclose(m.exit_px, 100 + side * np.array([0.10, 0.105, 0.0]))
            np.testing.assert_array_equal(m.exit_at, [37, 37, 38])

    def test_cent_widths_retain_thresholds_from_single_precision_inputs(self):
        bars = flat()
        bars[36, 1:3] = [100.55, 99.46]
        widths = np.array([54, np.inf], dtype=np.float32)
        m = mark_exits(bars, 35, 1, widths, widths[::-1], 3)
        np.testing.assert_array_equal(m.reason, [STOP, TARGET])
        np.testing.assert_allclose(m.exit_px, [99.46, 100.54])

    def test_prefix_ends_at_first_hole_and_retains_completed_actions(self):
        bars = flat()
        bars[36, 2] = 99.95
        bars[38, 1] = 101
        for n in (0, 36, 37, 38, 39, 40):
            m = mark_exits(bars[:n], 35, 1, [5, 10, np.inf], [10, 10, np.inf], 3)
            expected = [
                STOP if n > 36 else MISSING,
                TARGET if n > 38 else MISSING,
                TIME if n > 39 else MISSING,
            ]
            np.testing.assert_array_equal(m.reason, expected)
            np.testing.assert_array_equal(m.entry_at, 36 if n > 36 else -1)
            np.testing.assert_array_equal(np.isnan(m.entry_px), n <= 36)
            np.testing.assert_array_equal(m.exit_at[~m.valid], -1)
            self.assertTrue(np.isnan(m.exit_px[~m.valid]).all())
            self.assertTrue(np.isnan(m.favorable_px[~m.valid]).all())
            self.assertFalse(m.intrabar[~m.valid].any() or m.both.any())
        bars[37] = np.nan
        m = mark_exits(bars, [35, 35, 37], 1, [5, 10, 10], 10, 3)
        np.testing.assert_array_equal(m.reason, [STOP, MISSING, MISSING])
        np.testing.assert_array_equal(m.entry_at, [36, 36, -1])

    def test_bad_action_inputs(self):
        for bad in [
            dict(t=-1),
            dict(t=35.5),
            dict(side=0),
            dict(stop_cents=0),
            dict(stop_cents=np.nan),
            dict(target_cents=2.5),
            dict(horizon=0),
            dict(horizon=1.1),
            dict(delay=0),
        ]:
            params = dict(t=35, side=1, stop_cents=5, target_cents=10, horizon=3)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                mark_exits(flat(), **(params | bad))
