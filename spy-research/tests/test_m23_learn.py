"""Known ridge coefficients, veto boundaries and all-year forecast replay."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m23_learn as m


def sample():
    events, paths = [], []
    for year, n in [(2020, 100), (2021, 2), (2022, 2)]:
        dates = pd.bdate_range(f"{year}-01-06", periods=n)
        for i, day in enumerate(dates):
            follow = 1 if i % 2 == 0 else -1
            for d in (1, -1):
                rule = d * follow
                key = dict(date=day.date().isoformat(), s=57000 if d == 1 else 59000)
                x = dict.fromkeys(m.FEATURES, 0.0)
                x.update(f_follow=follow, f_reaction=0.1)
                events.append(dict(**key, d=d, rule=rule, kind="pre", **x))
                for side in (1, -1):
                    for delay in (6, 12):
                        value = 250 + 1000 * follow if side == rule and delay == 6 else 9875
                        paths.append(dict(**key, side=side, delay=delay, trail_gross=value))
    return pd.DataFrame(events), pd.DataFrame(paths)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, cls.p = sample()
        cls.scores, fits = m.fit(cls.e, cls.p)
        cls.fits = json.loads(json.dumps(fits, allow_nan=False))

    def test_closed_form_and_discretion_limited_to_veto(self):
        # Centered response = 10*f_follow. With 200 rows, penalty 200
        # predicts half the variation and leaves the $2.50 intercept intact.
        row = self.fits["2021"]
        j = m.FEATURES.index("f_follow")
        self.assertEqual((row["n"], row["dates"], row["omitted"]), (200, 100, 0))
        self.assertEqual((row["center"][j], row["scale"][j]), (0, 1))
        self.assertEqual(row["coef"][j], 5)
        self.assertEqual(np.count_nonzero(row["coef"]), 1)
        self.assertEqual(row["scale"][m.FEATURES.index("f_reaction")], 1)
        first = self.scores.iloc[:4]
        np.testing.assert_array_equal(first.predicted_gross, [7.5, 7.5, -2.5, -2.5])
        np.testing.assert_array_equal(first.prior_gross, 2.5)
        np.testing.assert_array_equal(first.full_side, [1, -1, -1, 1])
        np.testing.assert_array_equal(first.base_side, [1, -1, 0, 0])
        self.assertTrue(self.scores[m.FLAGS].eq(1).all().all())
        self.assertEqual(self.fits["2022"]["n"], 204)

    def test_matched_keys_and_no_use_of_stress_or_reverse_side(self):
        p = self.p.copy()
        p.loc[p.trail_gross.eq(9875), "trail_gross"] = np.nan
        scores, fits = m.fit(self.e[::-1], p.sample(frac=1, random_state=11))
        pd.testing.assert_frame_equal(self.scores, scores)
        self.assertEqual(fits, self.fits)
        p.loc[p.date.ge("2021"), "trail_gross"] = -10000
        changed, fits = m.fit(self.e, p)
        pd.testing.assert_frame_equal(changed.iloc[:4], self.scores.iloc[:4])
        self.assertEqual(fits["2021"], self.fits["2021"])
        self.assertNotEqual(fits["2022"], self.fits["2022"])
        with self.assertRaises(ValueError):
            m.fit(self.e, p.iloc[:-1])
        with self.assertRaises(ValueError):
            m.fit(self.e, p.assign(delay=6))

    def test_no_training_support_keeps_rule_and_marks_veto_unknown(self):
        p = self.p.copy()
        p.loc[p.date.lt("2021"), "trail_gross"] = np.nan
        scores, fits = m.fit(self.e, p)
        first = scores.iloc[:4]
        self.assertEqual((fits["2021"]["n"], fits["2021"]["omitted"]), (0, 200))
        self.assertEqual(fits["2022"]["n"], 4)
        self.assertTrue(first.predicted_gross.isna().all() and first.prior_gross.isna().all())
        np.testing.assert_array_equal(first.full_side, [1, -1, -1, 1])
        np.testing.assert_array_equal(first.base_side, 0)
        self.assertTrue(m.verify(self.e, scores, fits))

    def test_cost_tie_and_portable_predictions(self):
        live = self.e.loc[self.e.date.ge("2021"), m.INPUTS]
        self.assertTrue(m.verify(live[::-1], self.scores[::-1], self.fits))
        with self.assertRaises(ValueError):
            m.verify(live, self.scores.assign(predicted_gross=0), self.fits)
        with self.assertRaises(ValueError):
            m.verify(live, self.scores.assign(n_long_trail=0), self.fits)
        fits = json.loads(json.dumps(self.fits))
        model = fits["2021"]
        model.update(intercept=3.72, coef=[0.0] * len(m.FEATURES))
        np.testing.assert_array_equal(m.predict(live, fits).base_side.iloc[:4], 0)
        model["intercept"] = 3.73
        np.testing.assert_array_equal(m.predict(live, fits).base_side.iloc[:4], [1, -1, -1, 1])
        model["latest"] = "2021-01-02"
        with self.assertRaises(ValueError):
            m.predict(live, fits)

    def test_date_direction_and_feature_contract(self):
        for change in [
            dict(kind="open"),
            dict(f_follow=-self.e.f_follow),
            dict(d=0),
            dict(f_age=5),
            dict(f_span=np.nan),
        ]:
            with self.assertRaises(ValueError):
                m.predict(self.e.assign(**change), self.fits)
