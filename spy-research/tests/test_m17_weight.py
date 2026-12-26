"""V17 dollar objectives, frozen inputs and paired execution denominators."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m17_learn as base
    from quant import m17_weight as weight
    from tests.test_m17_learn import example
    from tools.m13_challenge import Months


@unittest.skipUnless(RESEARCH, "research dependencies")
class DollarSensitivity(unittest.TestCase):
    def test_uniform_stops_reproduce_original_cash_predictions(self):
        clock, breadth, paths = example()
        old, fits = base.forecasts(clock, breadth, paths)
        snapshot = json.dumps(fits, allow_nan=False)
        new, report = weight.forecasts(clock, breadth, paths, fits)
        self.assertEqual(snapshot, json.dumps(fits, allow_nan=False))
        expected = old.loc[old.s.ne(3600), base.ID + weight.FIELDS].reset_index(drop=True)
        pd.testing.assert_frame_equal(new, expected)
        self.assertEqual(report["2021"]["es"]["effective_n"], 4)
        self.assertEqual(report["2025"]["breadth"]["effective_n"], 8)

    def test_equivalent_dollar_loss_uses_priced_rows_and_original_means(self):
        clock, breadth, paths = example()
        clock["pts"] = [20.0, 4, 8, 20, 20, 12, 20] * 3
        _, fits = base.forecasts(clock, breadth, paths)
        scores, report = weight.forecasts(clock, breadth, paths, fits)
        first = report["2021"]["breadth"]
        json.dumps(report, allow_nan=False)
        self.assertEqual(first["cap_n"], 1)
        self.assertEqual(first["n"], 4)
        self.assertEqual(first["omitted"], 2)
        self.assertEqual(first["common_center"], fits["2021"]["breadth"]["common_center"])
        pts = np.array([4, 8, 12, 20])
        self.assertAlmostEqual(first["mean_pts2"], np.mean(pts**2))
        self.assertAlmostEqual(first["effective_n"], (pts**2).sum() ** 2 / (pts**4).sum())
        self.assertAlmostEqual(first["cap_weight_share"], 400 / (pts**2).sum())
        self.assertEqual(first["year_weight_share"], {"2020": 1.0})
        x = base.inputs(clock, breadth).loc[[1, 2, 5, 6], first["terms"]].to_numpy(float)
        folded = np.column_stack((np.ones(len(x)), abs(x) - abs(x).mean(axis=0)))
        risk = pts * 5.0
        for term, design, dollars in (("common", folded, 20.0), ("direction", x, 30.0)):
            # Solve in dollars without transforming the target or computing row weights.
            dim = design.shape[1]
            penalty = np.sqrt(1600 * np.mean(risk**2))
            matrix = np.vstack((risk[:, None] * design, penalty * np.eye(dim)))
            rhs = np.r_[np.full(len(x), dollars), np.zeros(dim)]
            beta = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
            np.testing.assert_allclose(first[term + "_coef"], beta, atol=1e-12)
        for term in ("common", "direction", "side"):
            subset = scores.loc[scores.s.eq(61200)]
            self.assertTrue(subset["breadth_" + term].equals(subset["es_" + term]))

    def test_no_test_period_weight_or_stress_training(self):
        clock, breadth, paths = example()
        _, original = base.forecasts(clock, breadth, paths)
        _, old_fit = weight.forecasts(clock, breadth, paths, original)
        clock.loc[clock.date.str.startswith("2021"), "pts"] = 20.0
        paths["z_long_gross"] = -99999.0
        _, new_fit = weight.forecasts(clock, breadth, paths, original)
        self.assertEqual(old_fit["2021"], new_fit["2021"])
        self.assertNotEqual(old_fit["2025"], new_fit["2025"])
        original["2021"]["es"]["common_center"][0] += 0.1
        with self.assertRaises(ValueError):
            weight.forecasts(clock, breadth, paths, original)

    def test_paired_two_side_error_and_approvals(self):
        clock, breadth, paths = example()
        old = clock.merge(paths, on=base.ID)
        old = old[old.cash.eq(1) & old.date.ge("2021")].copy()
        old["es_common"], old["es_direction"], old["es_side"] = 0.0, 0.0, 0
        new = old.assign(es_common=5.0, es_direction=-10.0, es_side=-1)
        months = Months(sorted(old.date.unique()), old.date)
        result = weight.compare(old, new, months, "es", "n")
        self.assertEqual((result["clocks"], result["canceled"], result["incomplete"]), (12, 2, 2))
        self.assertEqual(result["approvals"]["added"], 12)
        errors = result["errors"]
        self.assertEqual(errors["n"], 8)
        self.assertEqual(errors["original"], (50**2 + 10**2) / 2)
        self.assertEqual(errors["weighted"], ((-5 - 50) ** 2 + (15 + 10) ** 2) / 2)
        self.assertEqual(errors["delta"], errors["delta_common"] + errors["delta_direction"])
        with self.assertRaises(ValueError):
            weight.compare(old, new.iloc[::-1], months, "es", "n")
