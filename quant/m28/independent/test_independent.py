"""Synthetic tests for the independent SPY checks. No market input files required."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .boundaries import failed
from .ledger import CENT, USD, Terms, cash_change, grid_prices, path, replay, risk_grid, size
from .peer_audit import independently_mark
from .selection import labels
from .v29_inputs import masked, votes
from .v29_ledger import CASES


def fixture(days=2):
    b = np.empty((days, 390, 5))
    b[:] = [100.0, 100.01, 99.99, 100.0, 500_000.0]
    return dict(
        dates=np.arange(20190102, 20190102 + days), bars=b, valid=np.ones((days, 390), bool)
    )


class IndependentTests(unittest.TestCase):
    def test_cash_and_prices(self):
        data = fixture()
        data["bars"][1, 1, 3] = 100.000071
        self.assertEqual(grid_prices(data)[1, 1, 3], 100 * USD + 71)
        self.assertEqual(cash_change(CENT // 2, 1), 1)
        self.assertEqual(cash_change(-CENT // 2, 1), -1)
        self.assertEqual(cash_change(-CENT // 2 + 1, 1), 0)

    def test_history_prefixes(self):
        data = fixture(23)
        times, valid, risk = risk_grid(data)
        self.assertFalse(valid[19].any())
        self.assertTrue(valid[20].all())
        data["bars"][20, 85:, :4] *= 1.20
        data["valid"][20, 85:] = False
        _, second, r = risk_grid(data)
        np.testing.assert_array_equal(second[20], times < 85)
        np.testing.assert_array_equal(r[20, times < 85], risk[20, times < 85])

    def test_stop_and_reversal(self):
        data = fixture()
        v = data["valid"][0]
        flag = np.zeros(390, bool)
        flag[19] = True
        # A pending opposing action remains subordinate to the active stop.
        data["bars"][0, 20, 2] = 99.49
        p = grid_prices(data)[0]
        a = path(p, v, 1, 16, 0.505, 390, flag, 2)
        self.assertEqual(a[4:7], (20, "stop", 99 * USD + 49 * CENT))
        p[20, 2] = 99 * USD + 99 * CENT
        b = path(p, v, 1, 16, 0.505, 390, flag, 2)
        self.assertEqual(b[4:7], (21, "signal", 100 * USD))
        p[21, :4] = 98 * USD
        self.assertEqual(path(p, v, 1, 16, 0.505, 390, flag, 2)[4:7], (21, "stop", 98 * USD))

    def test_cutoff_first_and_gap(self):
        data = fixture()
        p = grid_prices(data)
        v = data["valid"]
        p[0, 389] = [99 * USD] * 4
        self.assertEqual(path(p[0], v[0], 1, 380, 0.50, 90)[4:7], (389, "cutoff", 99 * USD))
        v[0, 20:23] = False
        p[0, 23, :] = 101 * USD
        x = path(p[0], v[0], 1, 16, 0.50, 90)
        self.assertEqual(x[3:7], (20, 23, "gap", 101 * USD))
        y = labels(p, v, np.full((2, 1), 0.50), np.array([14]))
        self.assertTrue(np.isnan(y[0]).all())
        self.assertTrue((y[1] == 0).all())

    def test_canceled_entry(self):
        data = fixture()
        data["valid"][0, 15] = False
        orders = pd.DataFrame(dict(day=[0, 1], t=[14, 14], side=[1, 1], risk=[0.25, 0.25]))
        z = replay(data, grid_prices(data), orders, Terms(), 2019)
        self.assertEqual(z["decisions"].status.tolist(), ["cancel_gap", "filled"])
        self.assertEqual(z["daily"].trades.tolist(), [0, 1])

    def test_equity_scales(self):
        cfg = CASES["three"]
        q, reserve = size(3_000_000, 0, 100 * USD, 1.0, cfg)
        x, _ = size(6_000_000, 0, 100 * USD, 1.0, cfg)
        self.assertTrue(44_000 < reserve <= 45_000)
        self.assertLessEqual(abs(x - 2 * q), 1)
        self.assertEqual(cfg.day_limit(6_000_000), 180_000)
        self.assertEqual(size(2_500_001, -10_000, 100 * USD, 0.1, cfg), (0, 0))

    def test_margin_gap_halts(self):
        data = fixture()
        data["bars"][0, 17, :4] = 103.0
        orders = pd.DataFrame(dict(day=[0, 1], t=[14, 14], side=[-1, -1], risk=[0.10, 0.10]))
        book = replay(data, grid_prices(data), orders, CASES["three"], 2019)
        self.assertEqual(book["decisions"].status.tolist(), ["filled", "floor"])
        self.assertEqual(book["trades"].margin_hit.tolist(), [1])
        self.assertEqual(book["trades"].floor_hit.tolist(), [0])
        self.assertGreater(book["daily"].equity.iloc[-1], 25_000)
        self.assertEqual(book["trades"].over_risk.tolist(), [1])
        b = replay(data, grid_prices(data), orders, CASES["below_two"], 2019)
        self.assertEqual(b["trades"].margin_hit.tolist(), [0, 0])

    def test_no_future_volume(self):
        data = fixture()
        data["bars"][0, 10:15, 4] = 1_000
        data["bars"][1, 10:15, 4] = 1_000
        data["bars"][0, 15:, 4] = 1.0
        data["bars"][1, 15:, 4] = 1.0e6
        orders = pd.DataFrame(dict(day=[0, 1], t=[14, 14], side=[1, -1], risk=[0.25, 0.25]))
        book = replay(data, grid_prices(data), orders, CASES["three"], 2019)
        self.assertEqual(book["trades"].qty.tolist(), [5, 5])

    def test_stale_and_future_peer(self):
        secs = np.arange(55800, 55980, 3)
        quotes = np.full((len(secs), 5), 100.0)
        quotes[:, 0] = secs
        quotes[1:, 1:] = 101.0
        marks = independently_mark(quotes)
        self.assertEqual(marks[0, 0], 101.0)
        self.assertTrue(np.isnan(marks[1, 0]))
        self.assertEqual(marks[1, 3], 101.0)
        quotes[secs >= 55860, 1:] = 90.0
        np.testing.assert_equal(independently_mark(quotes)[0], marks[0])

    def test_roll_dates(self):
        x = np.array([20230308, 20230309, 20230317, 20230320, 20230421])
        np.testing.assert_equal(masked(x), [False, True, True, False, False])

    def test_two_readings_and_reversal(self):
        p = SimpleNamespace(
            valid=np.ones((2, 4), bool),
            times=np.array([14, 19, 24, 364]),
            spot=np.full((2, 4), 100.0),
            risk=np.full((2, 4), 0.3),
        )
        gross = np.zeros((2, 4, 2))
        gross[0, 0, 0] = 0.10
        gross[0, 2, 0] = 0.10
        gross[0, 3, 1] = 0.10
        gross[1, 0, 0] = 0.10
        current, accepted, _ = votes(p, gross)
        np.testing.assert_equal(current[0], [1, 0, 1, -1])
        np.testing.assert_equal(accepted[0], [False, False, True, False])
        self.assertFalse(accepted[1].any())

    def test_strength_is_product(self):
        a = np.array([[101.1, 101.1, 101.1, 100.1, 100.1, 100.7, 100.7, 100.7, 100.7, 100.7]])
        score = failed(a, a, np.ones_like(a), np.array([1.0]), np.array([100.0]), np.array([101.0]))
        self.assertAlmostEqual(float(score[0]), -0.45, places=6)


if __name__ == "__main__":
    unittest.main()
