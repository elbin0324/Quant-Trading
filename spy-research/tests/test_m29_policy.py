"""Smoke checks for the integrated research policy, funding and all lower-level kernels."""

import unittest
from types import SimpleNamespace

import numpy as np

from quant.m28 import execution
from quant.m28.execution.test_execution import market, order
from quant.m29 import capital, confirmation


def load_tests(loader, suite, pattern):
    for name in [
        "execution.test_execution",
        "learning.test_model",
        "learning.test_peers",
        "structure.test_structure",
        "structure.test_auction",
        "independent.test_independent",
    ]:
        suite.addTests(loader.loadTestsFromName("quant.m28." + name))
    return suite


class Policy(unittest.TestCase):
    def test_confirmation_reversal(self):
        x = np.ones((2, 7))
        p = SimpleNamespace(
            valid=x.astype(bool),
            times=np.arange(14, 45, 5),
            spot=x * 100,
            risk=x,
            dates=np.array([20190204, 20190205]),
            features={"vwap_dist": x, "session_move": x},
        )
        q = np.zeros((*x.shape, 2))
        q[0, [0, 2, 6], 0] = 1.0
        q[0, 3:5, 1] = 1.0
        q[1, 0, 0] = 1.0
        o, ctl = confirmation.plan(p, q, "repeat", "reverse")
        self.assertEqual(o.t.tolist(), [24, 34])
        self.assertEqual(o.side.tolist(), [1, -1])
        self.assertEqual(np.flatnonzero(ctl["exit_long"][0]).tolist(), [29, 34])
        book = execution.simulate(market(2), o, controls=ctl)
        self.assertEqual(book.trades.exit_t.tolist(), [31, 46])
        self.assertEqual(book.trades.reason.tolist(), ["signal", "signal"])

    def test_fraction(self):
        d = market(2)
        d["bars"][0, 3, :4] = 110.0
        cf = capital.fractional(3, 0.015, participation=0.0)
        b = execution.simulate(d, [order(hold=1), order(day=1, hold=1)], cf)
        self.assertGreater(b.trades.qty[1], b.trades.qty[0])
        self.assertGreater(b.trades.qty[0], 300)
        self.assertTrue((b.trades.reserve <= b.trades.cash_before * 0.015 + 0.005).all())
        self.assertAlmostEqual(b.fills.net.sum(), b.summary["net"])

    def test_liquidity(self):
        d = market()
        d["bars"][0, :5, 4] = 5000
        d["bars"][0, 5:, 4] = 1000000
        b = execution.simulate(d, [order(t=4)], capital.PROFILES["three"])
        self.assertEqual(b.trades.qty.iloc[0], 25)
        with self.assertRaises(ValueError):
            execution.Config(gross_limit=3, maintenance=0.5).array()

    def test_margin_before_gap_exit(self):
        d = market(2)
        d["bars"][0, 3, :4] = 103.5
        b = execution.simulate(
            d,
            [order(risk=0.15, side=-1), order(day=1)],
            capital.fractional(3, 0.015, participation=0.0),
        )
        self.assertTrue(b.trades.margin_hit.iloc[0])
        self.assertEqual(b.trades.reason.iloc[0], "stop")
        self.assertEqual(b.decisions.status.iloc[-1], "floor")
        self.assertGreater(b.trades.equity.iloc[0], 25000)
