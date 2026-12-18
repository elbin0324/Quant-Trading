"""Synthetic invariants for the fixed Model 9 two-contract stability audit."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_stability as m

DAYS = ["2025-01-02", "2025-01-03", "2025-02-03", "2025-03-03"]


@unittest.skipUnless(RESEARCH, "research dependencies")
class Stability(unittest.TestCase):
    def test_day_weights_and_date_mix_are_separate(self):
        # Passing proposals are three times as common on the better date.
        a = pd.DataFrame(
            dict(
                date=np.repeat(DAYS[:2], 4),
                est_gross=[8, 8, 8, 7.44, 8, 7.44, 0, -2],
                net=[20, 20, 20, 10, -10, 0, 0, 0],
            )
        )
        contrast = m.composition(a, DAYS)
        self.assertEqual(contrast["raw"], 10)
        self.assertEqual((contrast["within"], contrast["date_mix"]), (5, 5))
        equal = m.matched(a, DAYS, [])
        self.assertEqual((equal["days"], equal["better"], equal["average"]), (2, 1, 0))
        self.assertEqual(equal["without_best"], -10)
        self.assertIsNone(m.composition(a.drop(3), DAYS))

    def test_exact_matching_drops_unpaired_plans_and_sides(self):
        a = pd.DataFrame(
            dict(
                date=[DAYS[0]] * 5 + [DAYS[1]] * 2,
                est_gross=[10, 0, 9, 1, 8, -1, 8],
                plan=["sweep", "sweep", "break", "break", "sweep", "break", "sweep"],
                side=[1, 1, -1, -1, -1, 1, 1],
                net=[50, -10, 20, 40, 10000, -200, 1000],
            )
        )
        result = m.matched(a, DAYS, ["plan", "side"])
        self.assertEqual((result["days"], result["cells"]), (1, 2))
        self.assertEqual(result["average"], 20)
        self.assertIsNone(result["without_best"])

    def test_calibration_bias_and_mse_are_in_gross_units(self):
        x = np.array([-1, 4, 8, 12, 15])
        y = 2 * x + 1
        a = pd.DataFrame(dict(date=[DAYS[0], *DAYS], est_gross=x, gross=y, net=y - 7.44))
        result = m.calibration(a, DAYS)
        self.assertAlmostEqual(result["slope"], 2)
        self.assertAlmostEqual(result["intercept"], 1)
        self.assertAlmostEqual(result["spearman"], 1)
        self.assertAlmostEqual(result["bias"], np.mean(x - y))
        self.assertAlmostEqual(result["mse_minus_zero"], np.mean((x - y) ** 2 - y**2))
        self.assertNotEqual(result["bias"], result["daily_bias"])
        self.assertIsNone(m.calibration(a.assign(est_gross=0), DAYS)["slope"])

    def test_month_samples_keep_pairing_and_idle_dates(self):
        daily = pd.DataFrame(dict(x=[10, -10, 0, 0], y=[2, -2, 0, 0], n=1), index=DAYS)
        monthly = m.sample_totals(daily)
        np.testing.assert_array_equal(monthly["x"], 0)
        self.assertEqual(monthly["n"].max(), 6)
        self.assertEqual(monthly["n"].min(), 3)
        session = m.sample_totals(daily, "day")
        self.assertTrue(session["x"].any())
        np.testing.assert_array_equal(session["x"], 5 * session["y"])
        np.testing.assert_array_equal(session["n"], 4)

    def test_concentration_respects_multiple_fills_per_session(self):
        fills = pd.DataFrame(
            dict(
                date=[DAYS[0], *DAYS],
                idx=np.arange(5),
                plan="break",
                side=1,
                reason="time",
                est_gross=8.5,
                net=[200, -180, 75, -50, 50],
            )
        )
        result = m.concentration(fills, fills.groupby("date").net.sum())
        self.assertEqual(result["without_best_positions"][0], -105)
        self.assertEqual(result["without_best_dates"][0], 20)
        self.assertEqual(result["without_best_month"], 0)

    def test_chronological_selection_budget_gap_and_release(self):
        rows = pd.DataFrame(
            dict(
                date=[DAYS[0]] * 5 + [DAYS[1]],
                idx=np.arange(6),
                risk=[200, 50, 120, 100, 100, 100],
                trigger=[1, 2, 10, 10, 60, 2],
                exit_s=[10, 9, 20, 20, 70, 10],
                reason=["stop", "time", "time", "gap", "time", "time"],
                net=[-200, 200, 100, 30, 80, 25],
                selected=[1, 0, 0, 1, 0, 1],
            )
        )
        self.assertEqual(m.checked_orders(rows), -145)
        rows.loc[2, "selected"] = 1
        with self.assertRaisesRegex(ValueError, "order mismatch"):
            m.checked_orders(rows)
