"""Small independent cases for the offline clock and sensitivity checks."""

import unittest
from collections import defaultdict

from quant import m17_verify_extras as extras
from quant import m17_verify_inputs as v
from quant.m17_verify import forecast, value


class ClockEvidence(unittest.TestCase):
    def test_published_endpoint_retest(self):
        t = 59400
        a = dict(
            mark_s=t,
            open_16=5000,
            open_15=5001,
            close_5=5004,
            close_1=5002,
            low_30=4998,
            high_30=5002,
            low_15=5000,
            high_15=5005,
            low_5=5002,
            high_5=5004,
            up=2,
            down=2,
        )
        a.update({f"s_{m}": t - m * 60 for m in (45, 16, 15, 5, 1)})
        r = dict(
            date="2025-01-06",
            s=t,
            mark_s=t,
            mark=5003,
            cash=1,
            pts=5,
            es_return=0.4,
            es_lag=0.4,
            es_impulse=0.6,
            es_location=0.2,
            es_pressure=0,
            es_extension=0.4,
            es_hold=0,
            es_retest=1,
            es_fail=0,
        )
        v.geometry(r, a, defaultdict(dict))
        with self.assertRaisesRegex(ValueError, "es_retest"):
            v.geometry(dict(r, es_retest=0), a, defaultdict(dict))
        with self.assertRaisesRegex(ValueError, "predecision endpoints"):
            v.geometry(r, dict(a, s_5=t - 299), defaultdict(dict))

    def test_past_hold_and_missing_mark(self):
        a = dict(date="2021-01-04", s=79200, mark_s=79200, quality="aligned", status="valid")
        self.assertEqual(v.eligible(a), "runway")
        self.assertEqual(v.eligible(dict(a, date="2021-07-07", mark_s=79193)), "late")
        self.assertEqual(v.eligible(dict(a, date="2021-06-11")), "roll")

    def test_age_and_missing_coverage(self):
        b = dict(
            s=59400,
            c_start=58440,
            c_end=59340,
            age_start=59,
            age_end=20,
            c_ok=1,
            c_sector=1,
            c_sign=0.25,
            c_cyclic=0,
            c_bond=0,
        )
        v.breadth(b)
        for z in (dict(age_start=60), dict(c_end=59341), dict(c_ok=0), dict(c_sign=0.3)):
            with self.assertRaises(ValueError):
                v.breadth({**b, **z})

    def test_combined_and_known_payoff(self):
        r = dict(
            cash=0,
            all_common=2,
            all_direction=4,
            all_side=1,
            n_entry=5000,
            n_long_gross=5,
            n_short_gross=None,
        )
        self.assertEqual(forecast(r, "combined"), (2, 4, 1))
        self.assertAlmostEqual(value(r, 1, "n", 3.72), 1.28)
        self.assertIsNone(value(r, -1, "n", 3.72))
        self.assertEqual(value(r, 0, "n", 3.72), 0)


class MirrorFits(unittest.TestCase):
    def test_signed_projection(self):
        fit = dict(common_center=[0.5, 0.75], common_coef=[2, 1, 4], direction_coef=[1, 0.5])
        self.assertEqual(v.project([1, -1], fit), (3.5, 0.5))
        self.assertEqual(v.project([-1, 1], fit), (3.5, -0.5))

    def test_unique_ridge_solution_and_penalized_intercept(self):
        # One row. Both the level and directional response equal one.
        prior = [
            dict(date="2020-01-28", x=1, n_entry=5000, n_long_gross=40, n_short_gross=0, pts=4)
        ]
        fit = dict(
            n=1,
            omitted=0,
            days=1,
            year=2021,
            first="2020-01-28",
            latest="2020-01-28",
            penalty=1600,
            terms=["x"],
            common_center=[1],
            rms=[1],
            common_coef=[1 / 1601, 0],
            direction_coef=[1 / 1601],
            mean_pts2=16,
            cap_n=0,
            cap_share=0,
            cap_weight_share=0,
            effective_n=1,
        )
        for weighted in (False, True):
            self.assertLess(v.ridge(fit, prior, "2021", ["x"], weighted=weighted), 1e-12)
            with self.assertRaisesRegex(ValueError, "normal equations"):
                v.ridge(dict(fit, common_coef=[1, 0]), prior, "2021", ["x"], weighted=weighted)

    def test_incremental_offers_keep_ties_and_gate_direction(self):
        cash = {}
        for i, d in enumerate([1, -2, 0, 5]):
            cash["2022-01-04", i] = dict(
                s=i, pts=5, breadth_common=0, breadth_direction=d, breadth_side=int(i == 3)
            )
        limits = {"2022": 2}
        self.assertEqual([a[1] for a in extras.pace_offers(cash, "pace", limits)], [-1, 1])
        self.assertEqual([a[1] for a in extras.pace_offers(cash, "breadth", limits)], [1])
        self.assertEqual([a[1] for a in extras.pace_offers(cash, "pace", {"2022": 6})], [1])


if __name__ == "__main__":
    unittest.main()
