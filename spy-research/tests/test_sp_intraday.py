"""Synthetic synchronized prices, minute bars and lagged SPY option books."""

import math
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.sp_gamma import Book, Surface
    from quant.sp_intraday import build, exposure, features, lookup, mark
    from quant.sp_setup import C, V, full_sessions

OLDER, PRIOR, DAY = "2020-12-30", "2020-12-31", "2021-01-04"


def book(day):
    return Book.from_frame(
        day,
        pd.DataFrame(
            [
                dict(expiry=DAY, strike=k, right=r, open_interest=oi, iv=0.08)
                for k in range(96, 105)
                for r, oi in (("C", k - 95), ("P", 2 * (105 - k)))
            ]
        ),
    )


def minutes():
    return np.tile([100.0, 100.5, 99.5, 100.0, 1000.0], (390, 1))


def tape(end=2100):
    t = np.arange(1800, end + 1, 3)
    i = np.arange(len(t))
    return np.column_stack((t, 100 + i % 7 / 100, 1000 + i % 11 / 4, 4000 + i % 13 / 4))


@unittest.skipUnless(RESEARCH, "requires the research extra")
class SnapshotClock(unittest.TestCase):
    def test_asof_lags_use_the_earlier_print_and_a_full_five_minutes(self):
        quotes = tape(2103)
        quotes = quotes[~np.isin(quotes[:, 0], [2088, 2100])]
        ok, index, ages, lag = lookup(quotes, np.array([1799, 2099, 2100, 2101]))
        np.testing.assert_array_equal(ok, [False, False, True, False])
        np.testing.assert_array_equal(
            quotes[index[0, [0, 1, 4, 20, 100]], 0], [2097, 2097, 2085, 2040, 1800]
        )
        np.testing.assert_array_equal(lag, [3])
        np.testing.assert_array_equal(ages, [[3, 3, 3]])
        # A nine-second hole must fail even if every grid lag is at most six seconds.
        broken = quotes[quotes[:, 0] != 2085]
        self.assertFalse(lookup(broken, np.array([2100]))[0][0])

    def test_last_change_cutoff_is_per_asset_and_measured_from_decision(self):
        for asset in (1, 2, 3):
            with self.subTest(asset=asset):
                quotes = tape(2103)
                quotes[(quotes[:, 0] >= 2070) & (quotes[:, 0] < 2103), asset] = 123
                ok, _, ages, _ = lookup(quotes, np.array([2100, 2101, 2103]))
                np.testing.assert_array_equal(ok, [True, False, True])
                np.testing.assert_array_equal(ages[:, asset - 1], [30, 0])

    def test_marks_use_first_print_with_independent_inclusive_tolerances(self):
        for offsets, expected in (
            ([5, 6, 8, 9, 65, 66, 68, 69], [6, 66, 9, 69]),
            ([5, 12, 73], [12, np.nan, 12, 73]),
            ([13, 72], [np.nan, 72, 13, 72]),
            ([6], [6, np.nan, np.nan, np.nan]),
        ):
            with self.subTest(offsets=offsets):
                quotes = np.column_stack((2100 + np.array(offsets), offsets))
                np.testing.assert_array_equal(mark(quotes, np.array([2100])), [expected])


@unittest.skipUnless(RESEARCH, "requires the research extra")
class IntradayFeatures(unittest.TestCase):
    def setUp(self):
        self.history = [minutes() for _ in range(20)]
        self.surface = Surface.prepare(DAY, 100, book(PRIOR), book(OLDER))

    def test_future_quotes_bars_and_confirmation_cannot_change_a_decision(self):
        bars = minutes()
        bars[32:35] = [
            [99.5, 99.8, 99.49, 99.6, 1000],
            [99.75, 100.1, 99.7, 100, 1500],
            [99.97, 100.2, 99.8, 100.02, 5000],
        ]
        # At 10:05 only 34 bars have closed at least a minute ago. The retest is bar 35.
        prefix = features(tape(), bars[:34], self.history, self.surface)
        bars[35:, :V] += 1
        bars[35:, V] *= 9
        quotes = tape(22800)
        quotes[quotes[:, 0] > 2100, 1:] += [1, 5, 25]
        full = features(quotes, bars, self.history, self.surface)
        np.testing.assert_array_equal(full[0], np.arange(2100, 22801, 90))
        self.assertEqual(prefix[4], full[4])
        for before, after in zip(prefix[:4], full[:4], strict=True):
            np.testing.assert_allclose(before, after[:1], rtol=0, atol=1e-12)
        confirmed = full[4][0].index("confirmed")
        np.testing.assert_array_equal(full[3][:2, confirmed], [0, 1])

    def test_scale_uses_lagged_twenty_bars_and_matching_minute_on_prior_days(self):
        bars = minutes()
        quotes = tape()
        self.assertEqual(features(quotes, bars, self.history, self.surface)[2][0], 1)
        # At 10:05 the window is 09:44 through 10:03 inclusive, indexed by bar start.
        bars[14:34, C] *= np.exp(np.arange(-10, 10) / 10000)
        bars[[13, 34], C] = 100.4
        for i, day in enumerate(self.history, 1):
            day[33, C] *= math.exp(i / 10000)
            day[[32, 34, 35], C] = 99.6
            day[29:34, V] = 2000
        _, spot, sigma, x, groups = features(quotes, bars, self.history, self.surface)
        expected = math.sqrt(sum(k * k for k in [*range(-10, 10), *range(1, 21)]) / 40)
        self.assertAlmostEqual(sigma[0], expected)
        row = dict(zip(sum(groups, []), x[0], strict=True))
        self.assertAlmostEqual(row["vol"], math.log(expected))
        self.assertAlmostEqual(row["volume"], math.log(0.5))
        for lag in (3, 12, 60):
            past = quotes[quotes[:, 0] == 2100 - lag, 1][0]
            self.assertAlmostEqual(row[f"spy_{lag}"], 10000 * math.log(spot[0] / past) / expected)
        ratio = np.log(quotes[:, 2] / quotes[:, 1])
        basis = 10000 * (ratio[-1] - np.median(ratio[:-1])) / expected
        self.assertAlmostEqual(row["dislocation"], basis)
        self.assertAlmostEqual(row["round_basis"], basis * row["round_mass"])

    def test_kernel_normalizes_each_side_and_time_before_localization(self):
        d = np.array([[-1.0, 0, 1], [-1.0, 0, 1]])
        move, basis = np.array([2.0, -1]), np.array([-3.0, 4])
        out = {}
        exposure(out, "call", d, np.array([[1, 1, 2], [20, 10, 10]]), move, basis)
        exposure(out, "put", d, np.array([30, 0, 0]), move, basis)
        k = math.exp(-0.5)
        mass = (1 + 3 * k) / 4
        np.testing.assert_allclose(out["call_mass"], [mass, mass])
        np.testing.assert_allclose(out["call_pull"], [k / 4, -k / 4])
        np.testing.assert_allclose(out["put_mass"], [k, k])
        np.testing.assert_allclose(out["put_pull"], [-k, -k])
        np.testing.assert_allclose(out["call_impulse"], move * mass)
        np.testing.assert_allclose(out["put_basis"], basis * k)

    def test_oi_and_gamma_use_distinct_side_weights_at_the_live_spot(self):
        quotes, bars = tape(), minutes()
        quotes[-1, 1] = 100.37
        bars[14:34, C] = 100.47
        _, _, sigma, x, groups = features(quotes, bars, self.history, self.surface)
        row = dict(zip(sum(groups, []), x[0], strict=True))
        table = self.surface.reprice([30], [100.47])
        d = 10000 * np.log(table["levels"] / 100.37) / sigma[0]
        kernel = np.exp(-0.5 * d**2)
        for side in ("call", "put"):
            for group, name, weights in (
                (2, "oi_" + side, table["oi_" + side]),
                (3, "gamma_" + side, table[side + "s"][0]),
            ):
                with self.subTest(name=name):
                    self.assertIn(name + "_mass", groups[group])
                    mass = np.average(kernel, weights=weights)
                    self.assertAlmostEqual(row[name + "_mass"], mass)
                    self.assertAlmostEqual(
                        row[name + "_pull"], np.average(kernel * d, weights=weights)
                    )
                    self.assertAlmostEqual(row[name + "_impulse"], mass * row["spy_60"])
                    self.assertAlmostEqual(row[name + "_basis"], mass * row["dislocation"])

    def test_wall_predates_range_and_latest_gamma_is_lagged(self):
        bars = minutes()
        bars[24] = [100, 101, 100, 101, 1000]
        bars[33, C] = 99.95
        bars[34] = [100, 102, 100, 102, 1000]
        _, _, sigma, x, groups = features(tape(2190), bars, self.history, self.surface)
        rows = [dict(zip(sum(groups, []), r, strict=True)) for r in x]
        # At 10:05 the 10:00 wall is 100, but the 09:55 wall at 101 was never touched.
        self.assertEqual(rows[0]["call_rejection"], 0)
        self.assertAlmostEqual(rows[0]["call_shift"] * sigma[0], 10000 * math.log(100 / 101))
        # The 10:05 repricing becomes available at the next decision, 10:06:30.
        self.assertAlmostEqual(rows[1]["call_shift"] * sigma[1], 10000 * math.log(102 / 100))
        self.assertEqual(rows[1]["put_rejection"], 1)

    def test_panel_retains_missing_marks_and_requires_complete_prior_data(self):
        dates = full_sessions("2020-11-01", DAY)[-21:]
        days = dict.fromkeys(dates, minutes())

        def panel(*books):
            with (
                patch("quant.sp_intraday.sessions", return_value=[(DAY, tape())]),
                patch("quant.sp_gamma.books", return_value=[(b.asof, b) for b in books]),
            ):
                return build(days, Path("."))

        older, recent = book(OLDER), book(PRIOR)
        labels, matrix, groups, _ = panel(older, recent)
        np.testing.assert_array_equal(labels, [DAY])
        self.assertEqual(matrix.shape, (1, 7 + sum(map(len, groups))))
        self.assertTrue(np.isnan(matrix[0, 3:7]).all())
        self.assertTrue(np.isfinite(matrix[0, 7:]).all())
        with self.assertRaisesRegex(ValueError, "No eligible"):
            panel(recent, book(DAY))
        days[dates[0]] = minutes()[:389]
        with self.assertRaisesRegex(ValueError, "No eligible"):
            panel(older, recent)
