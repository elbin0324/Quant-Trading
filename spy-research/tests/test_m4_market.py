"""Isolation checks for the published clock and the prior volume map."""

import unittest
from datetime import date, timedelta
from importlib.util import find_spec

if find_spec("numpy"):
    import numpy as np

    from quant.m4_market import book, features, flow_features, profile, references, regime


@unittest.skipUnless(find_spec("numpy"), "research extra")
class MarketTests(unittest.TestCase):
    @staticmethod
    def candles():
        m = np.arange(1380)
        close = 5000 + (m % 4) * 0.25
        return np.column_stack((m, close, close + 1, close - 1, close, 10 + m % 5))

    def test_only_prior_close_and_profile(self):
        # A deliberately large closing move today must not change any earlier anchor.
        bars = self.candles()
        row = book(bars, False)
        records = [((date(2023, 1, 1) + timedelta(days=i)).isoformat(), row) for i in range(22)]
        first = list(references(records))
        records[-1] = (records[-1][0], dict(row, close=6000, high=6001))
        second = list(references(records))
        self.assertEqual(first[-1][1], second[-1][1])
        np.testing.assert_equal(first[-1][2]["hist"], second[-1][2]["hist"])
        _, levels, prior = first[-1]
        self.assertEqual(len(prior["closes"]), 21)
        self.assertIn("value_poc", [n for n, *_ in levels])
        self.assertIn("ema_21_day", [n for n, *_ in levels])
        self.assertNotIn("ema_200_day", [n for n, *_ in levels])
        names = list(references(records + [("2023-02-20", None)]))[-1]
        self.assertFalse(names[1])

    def test_volume_mode_is_inside_area(self):
        a = self.candles()
        a[500, 1:5] = 4994
        a[500, 5] = 1e6
        self.assertEqual(profile(a), (4994.0, 4994.0, 4994.0))

    def test_nq_bars_are_published_two_seconds_after_close(self):
        flow = np.ones((16, 9))
        flow[:, 0] = np.arange(16)
        flow[:, 1:3] = 19000.0
        flow[:, 3:8] = [100, 60, 40, 20, 40]
        flow[-1, 6] = -100
        one = flow_features(flow, 901, 19000, 1)
        self.assertEqual(one["flow_known"], 0)
        two = flow_features(flow, 902, 19000, 1)
        self.assertEqual(two["flow_net1"], 0.2)
        self.assertEqual(two, flow_features(flow[:-1], 902, 19000, 1))
        self.assertEqual(flow_features(flow, 962, 19000, 1)["flow_net1"], -1)
        self.assertEqual(flow_features(flow, 902, 21000, 1)["flow_known"], 0)
        self.assertEqual(flow_features(None, 902, 19000, 1)["flow_known"], 0)

    def test_macro_clock(self):
        d = "2022-02-14"
        m = {d: {"asof": "2022-02-11", "vix": "26.4"}}
        news = {d: [(52000, "CPI")]}
        self.assertEqual(regime(d, 52059, m, news)["news_any"], 0)
        self.assertEqual(regime(d, 52060, m, news)["news_large"], 1)
        self.assertEqual(regime(d, 64000, m, news)["news_any"], 0)
        with self.assertRaises(ValueError):
            regime(d, 52060, {d: {"asof": d}}, news)

    def test_only_known_ohlcv_and_ticks(self):
        a = self.candles()
        t = np.arange(0, 82800, 3)
        q = np.column_stack((t, 5000 + (t % 3)))
        event = dict(s=60000, i=20000, side=1, mark=5000, atr=2, start=0)
        stub = book(a, False)
        prior = dict(prev=stub, closes=np.full(21, 5000.0), hist=stub["stats"])
        x = features(q, event, prior, a, "2024-01-03", {}, {})
        q[20001:, 1] = 4000
        a[1000:, 5] *= 100
        self.assertEqual(features(q, event, prior, a, "2024-01-03", {}, {}), x)
