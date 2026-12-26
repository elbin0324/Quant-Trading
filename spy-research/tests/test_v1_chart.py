"""Synthetic SPY chart tests. No historical prices, outcomes or model fits."""

import unittest
from importlib.util import find_spec

NUMPY = find_spec("numpy") is not None
if NUMPY:
    import numpy as np

    from quant.v1_chart import C, H, L, O, V, features


def flat():
    return np.tile([100.0, 100.1, 99.9, 100.0, 1000.0], (390, 1))


def walk(seed):
    rng = np.random.default_rng(seed)
    price = 100 + np.r_[0, rng.integers(-6, 7, 390)].cumsum() / 100
    op, close = price[:-1], price[1:]
    high = np.maximum(op, close) + rng.integers(0, 5, 390) / 100
    low = np.minimum(op, close) - rng.integers(0, 5, 390) / 100
    return np.column_stack((op, high, low, close, rng.integers(50, 10000, 390)))


@unittest.skipUnless(NUMPY, "requires NumPy")
class ChartContext(unittest.TestCase):
    def test_every_decision_matches_an_independent_prefix(self):
        history = [walk(i) for i in range(20)]
        bars = walk(20)
        times = np.arange(35, 376, 2)
        panel = features(bars, history, times)
        self.assertEqual(len(panel), 44)
        for col in panel.values():
            self.assertEqual(col.shape, (171,))
            self.assertEqual(col.dtype.kind, "f")
            self.assertTrue(np.isfinite(col).all())
        for i, cutoff in enumerate(times):
            row = features(bars[:cutoff], history, [cutoff])
            self.assertEqual(list(row), list(panel))
            np.testing.assert_allclose(
                [row[k][0] for k in row],
                [panel[k][i] for k in row],
                rtol=1e-13,
                atol=1e-13,
                err_msg=f"decision at minute {cutoff}",
            )

    def test_never_reads_the_boundary_or_later(self):
        history = [flat()] * 20
        bars = walk(23)
        before = features(bars, history, [35, 163])
        bars[163:] = np.nan
        after = features(bars, history, [35, 163])
        for k in before:
            np.testing.assert_array_equal(before[k], after[k])

    def test_reject_incomplete_or_invalid_observations(self):
        bars = flat()
        for times in ([], [34], [36], [35.0]):
            with self.assertRaises(ValueError):
                features(bars[:35], [bars] * 20, times)
        with self.assertRaises(ValueError):
            features(bars, [bars] * 19, [35])
        with self.assertRaises(ValueError):
            features(bars, [bars[:389]] * 20, [35])
        bars[34, V] = 0
        with self.assertRaises(ValueError):
            features(bars, [flat()] * 20, [35])

    def test_flat_session_has_finite_neutral_context(self):
        bars = flat()
        bars[:, :4] = 100
        row = features(bars, [bars] * 20, [35])
        self.assertTrue(np.isfinite(list(row.values())).all())
        self.assertEqual(row["atr10"][0], 1)
        self.assertEqual(row["volume_rank"][0], 0.5)
        self.assertEqual(row["room_up"][0], 100)
        self.assertEqual(row["room_down"][0], 100)
        for name in (
            "pressure",
            "efficiency",
            "close_location",
            "compression",
            "breakout",
            "sweep",
        ):
            self.assertEqual(row[name][0], 0)

    def test_clock_matched_volume_pressure_and_expanding_vwap(self):
        history = [flat() for _ in range(20)]
        for i, day in enumerate(history):
            day[34, V] = 500 if i < 5 else 1000 if i < 15 else 2000
            day[35, V] = 1_000_000
        bars = flat()
        bars[34, C] = 100.1
        bars[34, V] = 3000
        row = features(bars, history, [35])
        self.assertEqual(row["volume_rank"][0], 1)
        self.assertAlmostEqual(row["relative_volume"][0], np.log(7 / 5))
        self.assertAlmostEqual(row["volume_surge"][0], np.log(3))
        self.assertAlmostEqual(row["pressure"][0], 3 / 7)
        vwap = 100 + (0.1 / 3) * 3 / 37
        self.assertAlmostEqual(row["vwap"][0], (100.1 / vwap - 1) * 10000)
        self.assertAlmostEqual(row["vwap_slope"][0], (vwap / 100 - 1) * 10000)
        bars[34, V] = 1000
        self.assertEqual(features(bars, history, [35])["volume_rank"][0], 0.5)

    def test_true_range_includes_gap_and_move_uses_previous_close(self):
        bars = flat()
        bars[34] = [100.90, 101.10, 100.80, 101, 1000]
        row = features(bars, [flat()] * 20, [35])
        self.assertAlmostEqual(row["atr10"][0], 0.29 / 101 * 10000)
        self.assertAlmostEqual(row["compression"][0], np.log(0.38 / 0.20))
        self.assertAlmostEqual(row["move1"][0], 100)
        self.assertAlmostEqual(row["body"][0], (101 / 100.90 - 1) * 10000)
        self.assertAlmostEqual(row["efficiency"][0], 1)

    def test_plateau_requires_both_confirmation_bars_before_event_window(self):
        bars = flat()
        bars[10, H] = 100.12
        bars[27:29, H] = 100.20
        bars[32, H] = 100.80
        row = features(bars, [flat()] * 20, [35, 37])
        np.testing.assert_allclose(
            row["pivot_high"], (100 / np.array([100.12, 100.20]) - 1) * 10000
        )
        np.testing.assert_allclose(row["range_high"], (100 / 100.20 - 1) * 10000)
        np.testing.assert_allclose(row["or_high"], (100 / 100.20 - 1) * 10000)
        np.testing.assert_array_equal(row["swing_bias"], [0, 0.5])
        np.testing.assert_array_equal(row["pivot_low"], row["range_low"])


@unittest.skipUnless(NUMPY, "requires NumPy")
class ChartEvents(unittest.TestCase):
    def assert_path(self, candles, **events):
        """Mirror every path and leave four identical level pairs in the book."""
        for sign in (1, -1):
            bars = flat()
            bars[30:35] = [100, 100.05, 99.95, 100, 1000]
            bars[35 - len(candles) : 35] = candles
            if sign == -1:
                bars[:, :4] = 200 - bars[:, [O, L, H, C]]
            row = features(bars, [flat()] * 20, [35])
            for key, expected in events.items():
                with self.subTest(direction=sign, event=key):
                    self.assertEqual(row[key][0], sign * expected)

    def test_sweep_push_and_retest_are_distinct_minutes(self):
        turn = [100, 100.04, 99.89, 99.97, 3000]
        push = [99.97, 100.08, 99.96, 100.07, 1000]
        test = [100.07, 100.09, 100.03, 100.06, 1000]
        self.assert_path([turn], sweep=1, push=0, retest=0)
        self.assert_path([turn, push], sweep=1, push=1, retest=0)
        self.assert_path(
            [turn, push, test], sweep=1, reclaim=0, push=1, retest=1, breakout=0, sweep_volume=1
        )
        # A renewed low invalidates a bullish push, even inside the push bar.
        push[L] = 99.88
        self.assert_path([turn, push, test], push=0, retest=0)

    def test_close_beyond_then_delayed_reclaim(self):
        self.assert_path(
            [
                [100, 100.01, 99.85, 99.87, 1000],
                [99.87, 100, 99.86, 99.97, 1000],
                [99.97, 100.07, 99.96, 100.06, 1000],
                [100.06, 100.08, 99.99, 100.04, 1000],
            ],
            sweep=0,
            reclaim=1,
            push=1,
            retest=1,
            breakout=0,
            break_retest=0,
        )

    def test_breakout_retest_requires_an_outside_open_and_close(self):
        cross = [100, 100.17, 99.99, 100.15, 1000]
        back = [100.15, 100.18, 100.09, 100.15, 2000]
        self.assert_path([cross], breakout=1, break_retest=0)
        self.assert_path(
            [cross, back], breakout=1, break_retest=1, break_volume=0.5, sweep=0, reclaim=0
        )
        back[O] = 100.09
        self.assert_path([cross, back], breakout=1, break_retest=0)
        back[C] = 100.09
        self.assert_path([cross, back], breakout=0, break_retest=0, reclaim=-1)

    def test_touch_only_and_opposed_sweeps(self):
        self.assert_path([[100, 100.05, 99.90, 100, 1000]], rejection=1, sweep=0)
        self.assert_path(
            [[100, 100.15, 99.85, 100, 2000]], sweep=0, sweep_volume=0, breakout=0, rejection=0
        )

    def test_previously_broken_high_can_be_support(self):
        bars = flat()
        bars[:35] = [100.15, 100.20, 100.07, 100.15, 1000]
        bars[30:35, L] = 100.12
        bars[34, L] = 100.09
        row = features(bars, [flat()] * 20, [35])
        self.assertEqual(row["sweep"][0], 1)
        self.assertAlmostEqual(row["prior_high"][0], (100.15 / 100.1 - 1) * 10000)
        self.assertAlmostEqual(row["room_down"][0], 0.05 / 100.15 * 10000)
