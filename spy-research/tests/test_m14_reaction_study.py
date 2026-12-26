"""Checks for the event-only fit and its separate chronological replay."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tests.test_m13_account import offer
    from tools import m14_reaction as m


def observations():
    return pd.DataFrame(
        dict(
            date=["2020-01-02"] * 4 + ["2020-12-31"],
            trigger=[1800, 1801, 1802, 3600, 56000],
            s=[1500, 1550, 1600, 3050, 55100],
            d=1,
            stage=1,
            rule=[1, -1, -1, 1, 1],
            f_rule=[1, -1, -1, 1, 1],
            f_night=[1, 2, 0, 0, -2],
            f_cash=[0, 0, 0, 0, 1],
            f_breadth=[0, 1, 0, 0.5, 0.1],
            f_acceptance=[0.5, -0.2, 0, 0, 1],
            pts=[10, 20, 10, 8, 10],
            n_long_net=[46.28, 30.03, -3.72, 0, 21.28],
            n_short_net=[np.nan, -53.72, np.nan, 0, -28.72],
        ),
        index=[4, 5, 6, 7, 8],
    )


@unittest.skipUnless(RESEARCH, "research dependencies")
class TestContinuation(unittest.TestCase):
    def test_gross_on_rule_side_only_and_cancellation(self):
        train = observations()
        test = train.loc[[4, 5, 7, 8], m.INPUT].assign(date="2021-01-05")
        raw, fit = m.fit_predict(train, test, year=2021)
        self.assertEqual((fit["n"], fit["unresolved"], fit["canceled"]), (4, 1, 1))
        self.assertEqual((fit["slots"], fit["weight"]), (3, 0.75))
        self.assertEqual((fit["cutoff"], fit["latest"]), ("2021-01-01", "2020-12-31"))
        self.assertTrue(raw.index.equals(test.index))
        design = np.array([[1, 1, 0, 0.5], [1, -2, -1, 0.2], [1, 0, 0.5, 0], [1, 1, 0.1, 1]])
        y = np.array([1, -0.5, 0, 0.5])
        weight = np.sqrt([1 / 8, 1 / 8, 1 / 4, 1 / 4])
        a = np.vstack([design * weight[:, None], 40 * np.eye(4)])
        b = np.r_[y * weight, np.zeros(4)]
        coef = np.linalg.lstsq(a, b, rcond=None)[0]
        np.testing.assert_allclose(fit["coef"], coef)
        np.testing.assert_allclose(raw.reaction_r, design @ coef)
        self.assertTrue(raw.side.eq(0).all())
        changed = test.assign(n_long_net=np.inf, n_short_net=1e10, v14_side=-1)
        again, _ = m.fit_predict(train, changed, year=2021)
        pd.testing.assert_frame_equal(raw, again, check_exact=True)

    def test_strict_fee_no_inversion_and_priority_under_both_delays(self):
        forecast = np.array([-0.5, 3.72 / 40, 0.2, 0.1])
        direction = [1, -1, -1, 1]
        signed, side = m.decision(forecast, direction, np.full(4, 8))
        np.testing.assert_allclose(signed, [0, -3.72 / 40, -0.2, 0.1])
        np.testing.assert_array_equal(side, [0, 0, -1, 1])
        day = "2025-01-08"
        q = pd.DataFrame([dict(offer(1600, date=day), s=i + 1000) for i in range(4)])
        q["f_rule"] = direction
        scores = q[m.ID].assign(side=side, reaction_r=forecast)
        ledger, result = m.replay(q, scores, [day])
        self.assertEqual(result["approved"], 2)
        self.assertEqual(result["routing"]["normal"], {"sent": 1, "occupied": 1})
        self.assertEqual(ledger.side.tolist(), [-1, -1])
        self.assertEqual(ledger.s.tolist(), [1002, 1002])
        np.testing.assert_allclose(ledger.net, [-8.72, -11.22])
        empty, summary = m.replay(q, scores.assign(side=0, reaction_r=-1), [day])
        self.assertTrue(empty.empty)
        self.assertIn("reason", empty)
        self.assertEqual(summary["accounts"]["normal"]["activity"]["hist"], [1, 0, 0, 0, 0])
        self.assertFalse(summary["verdict"]["pass"])
        json.dumps(summary, allow_nan=False)
        with self.assertRaises(ValueError):
            m.replay(q, scores.assign(side=1), [day])

    def test_annual_event_sample_never_learns_from_grid_or_future(self):
        seed = observations()
        grid = seed.assign(s=np.nan, f_rule=0, n_long_net=1e6, date="2025-01-03")
        first = seed.assign(date="2021-01-04")
        next_year = seed.assign(date="2022-02-01")
        offers = pd.concat([next_year, first], ignore_index=True)
        result, fits = m.forecasts(pd.concat([seed, grid]), offers)
        self.assertEqual((fits["2021"]["input_n"], fits["2022"]["input_n"]), (5, 10))
        self.assertTrue(offers[m.ID].equals(result[m.ID]))
        changed, _ = m.forecasts(seed, offers.assign(n_long_net=500))
        pd.testing.assert_frame_equal(changed.iloc[5:], result.iloc[5:], check_exact=True)
        self.assertFalse(np.allclose(changed.reaction_r[:5], result.reaction_r[:5]))
        for bad in (
            seed.assign(s=np.nan),
            seed.assign(date="2021-01-04"),
            seed.assign(f_rule=0),
            seed.assign(n_long_net=np.inf),
            pd.concat([seed, seed]),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(bad, first, year=2021)
        with self.assertRaises(ValueError):
            m.fit_predict(seed, next_year, year=2021)
