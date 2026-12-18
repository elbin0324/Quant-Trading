"""Check signal interpretation, gating, and screen timing on controlled examples."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(
    find_spec(k) for k in ("numpy", "pandas", "duckdb", "exchange_calendars", "threadpoolctl")
)
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m8_learn as m
    from quant.m8_account import score_summary
    from tools.m8_train import predictors
    from tools.m8_veto import vetoes


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Estimation(unittest.TestCase):
    def test_weighted_share_recovers_sample_mean_dollars(self):
        x = pd.DataFrame({"constant": [1.0] * 5})
        y = np.array([-0.2, -1.0, 1.6, 0.0, 1.0])
        w = np.array([1.0, 3.0, 4.0, 9.0, 1.0])
        mag = m.estimate(x, abs(y), w, size=True)
        share = m.estimate(x, y > 0, w * abs(y))
        q = m.sigmoid(m.signal(share, x))
        np.testing.assert_allclose(np.exp(m.signal(mag, x)) * (2 * q - 1), w @ y / w.sum())
        self.assertEqual(mag["scale"], [1.0])
        self.assertAlmostEqual(share["coef"][0], 0.0, places=12)

    def test_overlay_does_not_reestimate_intercept_or_affect_missing_rows(self):
        x = pd.DataFrame({"k": [-1.0, 1.0, -2.0, 2.0]})
        w = np.array([1.0, 2.0, 1.0, 4.0])
        spec = m.estimate(x, np.array([0, 1, 0, 1]), w, offset=np.full(4, 0.4))
        self.assertEqual(spec["intercept"], 0)
        self.assertGreater(spec["coef"][0], 0)
        self.assertAlmostEqual(w @ m.signal(spec, x), 0.0)
        mask = np.array([True, False, True, False])
        x.loc[~mask, "k"] = np.nan
        np.testing.assert_array_equal(m.apply_layer(spec, x, mask)[~mask], 0)
        np.testing.assert_array_equal(m.apply_layer(None, x, mask), 0)

    def test_invalid_samples_and_feature_schema(self):
        x = pd.DataFrame({"k": [-1.0, 1.0], "m": [2.0, 3.0]})
        y = np.array([0, 1])
        for w in ([0, 0], [0, -1], [np.nan, 1]):
            with self.assertRaises(ValueError):
                m.estimate(x, y, np.array(w))
        spec = m.estimate(x, y, np.ones(2))
        for bad in (x[["m", "k"]], x.assign(k=np.inf), x[["k", "k"]]):
            with self.assertRaises(ValueError):
                m.signal(spec, bad)

    def test_future_and_trade_outputs_are_excluded(self):
        a = pd.DataFrame(
            [
                dict(
                    date="2024-12-31",
                    gross=100,
                    slow_gross=-120,
                    entry=10,
                    exit=12,
                    reason="time",
                    plan="break",
                    m_es300=0.4,
                    r_move=1,
                )
            ]
        )
        self.assertEqual(set(predictors(a)), {"date", "plan", "m_es300", "r_move"})
        with self.assertRaisesRegex(ValueError, "History"):
            m.fit(a, a, 2025)

    def test_input_score_is_weighted_by_payoff_and_normalized_by_risk(self):
        b = pd.DataFrame(
            dict(
                date=["2025-03-01", "2025-04-01"],
                pts=[10, 20],
                gross=[50, -50],
                q_clock=[0.75, 0.75],
                clock=[25, 50],
                window=[1, 2],
                o_zero=[0, 1],
                o_known=[0, 1],
            )
        )
        s = score_summary(b, "clock", "null")
        self.assertAlmostEqual(s["share_loss"], (0.25**2 + 0.5 * 0.75**2) / 1.5)
        self.assertAlmostEqual(s["gross_mse"], (0.5**2 + 1.0) / 2)
        self.assertEqual(s["groups"]["same_day"]["n"], 1)
        self.assertIsNone(s["groups"]["overnight"])

    def test_veto_needs_all_markets_available_and_strictly_opposed(self):
        t = pd.DataFrame(
            {k: [-1, -1, 1, -1] for k in ("m_es300", "m_es1800", "m_nq1800", "m_rty1800")}
        )
        for k in ("m_valid300", "m_valid1800", "m_nqok1800", "m_rtyok1800"):
            t[k] = 1
        t.loc[1, "m_nqok1800"] = 0
        t.loc[3, "m_es300"] = 0
        p = pd.DataFrame(dict(reaction=[6, 6, -6, 6], cue=[1, -1, 1, 1]))
        flags = vetoes(t, p)
        self.assertFalse(flags["base"].any())
        self.assertEqual(flags["agreement"].tolist(), [False, True, True, False])
        self.assertEqual(flags["trend"].tolist(), [True, False, True, False])
        self.assertEqual(flags["both"].tolist(), [True, True, True, False])
