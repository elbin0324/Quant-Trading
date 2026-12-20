"""Known payoff pairs and forward-only checks for the Model 13 classifier."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits

    from quant import m13_learn as m


def sample():
    # Four pairs with follow advantages of +0.25, +0.75, -0.50 and 0 R.
    train = pd.DataFrame(0.0, index=[19, 3, 5, 6], columns=m.FEATURES)
    train = train.assign(
        date=["2020-01-02", "2020-05-05", "2020-09-30", "2020-09-30"],
        d=[1, -1, 1, -1],
        stage=1,
        atr=1.25,
        current_atr=1.25,
        pts=10,
    )
    test = train.iloc[[0, 1, 1]].copy()
    test["date"] = ["2020-10-01", "2021-03-10", "2021-03-10"]
    long = train.d * [12.5, 37.5, -25.0, 0.0]
    train["n_long_net"] = 10 + long - m.COST
    train["n_short_net"] = 10 - long - m.COST
    return train, test


@unittest.skipUnless(RESEARCH, "research dependencies")
class DirectionalShare(unittest.TestCase):
    def setUp(self):
        self.enterContext(threadpool_limits(1))

    def test_weighted_share_scale_reversal_and_audit(self):
        train, test = sample()
        test["pts"] = [10, 10, 20]
        q, audit = m.fit_predict(train, test, year=2021)
        self.assertTrue(q.index.equals(test.index))
        np.testing.assert_allclose(q.p_follow, 2 / 3)
        np.testing.assert_allclose(q.mag_r, 0.375)
        np.testing.assert_allclose(q.raw_common_r, 0.2)
        np.testing.assert_allclose(q.common_r, 0.1)
        np.testing.assert_allclose(q.edge_r, 0.125)
        np.testing.assert_allclose(q.p_long, [7.53, -4.97, -6.22])
        np.testing.assert_allclose(q.p_short, [-4.97, 7.53, 18.78])
        np.testing.assert_array_equal(q.best_side, [1, -1, -1])
        np.testing.assert_allclose(q.score, [7.53 / 50, 7.53 / 50, 18.78 / 100])
        a = json.loads(json.dumps(audit, allow_nan=False))
        self.assertEqual((a["n"], a["contrast_n"], a["contrast_mass_r"]), (4, 3, 1.5))
        self.assertEqual((a["calibration_n"], a["eval_n"], a["scored"]), (1, 2, 3))
        self.assertEqual((a["days"], a["months"]), (3, 3))
        self.assertEqual(a["first"], "2020-01-02")
        self.assertEqual(a["latest"], "2020-09-30")
        self.assertEqual(a["cutoff"], "2020-10-01")
        self.assertEqual(a["features"], list(m.FEATURES))
        self.assertFalse(any(c.startswith(("n_", "z_", "placebo_")) for c in a["features"]))

    def test_fee_offset_cancellations_ties_and_missing_pairs(self):
        train, test = sample()
        train[m.OUTCOMES] = -m.COST
        train.loc[19, "n_long_net"] = np.nan
        train.loc[3, m.OUTCOMES] = [0, 0]
        q, a = m.fit_predict(train, test, year=2021)
        self.assertEqual((a["n"], a["unresolved"], a["contrast_n"]), (3, 1, 0))
        np.testing.assert_allclose(q.raw_common_r, m.COST / (3 * 50))
        np.testing.assert_allclose(q.p_follow, 0.5)
        np.testing.assert_allclose(q.mag_r, 0)
        np.testing.assert_allclose(q.edge_r, 0)
        np.testing.assert_allclose(q.p_long, -m.COST + m.COST / 6)
        np.testing.assert_allclose(q.p_short, q.p_long)
        np.testing.assert_array_equal(q.best_side, test.d)
        self.assertTrue((q.score < 0).all())

    def test_wider_stops_do_not_increase_classifier_weight_for_same_risk_multiple(self):
        train, test = sample()
        train["pts"] = [10, 10, 20, 20]
        diff = train.d * [25, 25, -50, -50]
        train["n_long_net"] = diff - m.COST
        train["n_short_net"] = -diff - m.COST
        q, audit = m.fit_predict(train, test, year=2021)
        np.testing.assert_allclose(q.p_follow, 0.5)
        np.testing.assert_allclose(q.mag_r, 0.5)
        np.testing.assert_allclose(q.edge_r, 0)
        self.assertEqual(audit["contrast_mass_r"], 2)

    def test_one_class_and_unclipped_large_moves(self):
        train, test = sample()
        train["n_long_net"] = -train.d * 500 - m.COST
        train["n_short_net"] = train.d * 500 - m.COST
        q, audit = m.fit_predict(train, test, year=2021)
        np.testing.assert_allclose(q.p_follow, 0)
        np.testing.assert_allclose(q.edge_r, 10)
        np.testing.assert_array_equal(q.best_side, -test.d)
        np.testing.assert_allclose(q.score, (500 - m.COST) / 50)
        self.assertEqual(audit["contrast_mass_r"], 40)

    def test_learning_changes_with_signal_and_ignores_live_labels_and_extra_rows(self):
        train, test = sample()
        train = pd.concat([train] * 200, ignore_index=True)
        signal = np.repeat([1, -1], 400)
        train["x_price_30m"] = signal
        train["n_long_net"] = signal * train.d * 25 - m.COST
        train["n_short_net"] = -signal * train.d * 25 - m.COST
        test["x_price_30m"] = [1, 1, -1]
        q, _ = m.fit_predict(train, test, year=2021)
        np.testing.assert_array_equal(q.best_side, [1, -1, 1])
        train["placebo_level_near"] = signal
        train["z_long_net"] = -train.n_long_net
        train["x_lookahead"] = signal
        dirty = test.assign(n_long_net=1e20, n_short_net=np.nan, x_lookahead=-1)
        again, _ = m.fit_predict(train, pd.concat([dirty, test]), year=2021)
        for other in (again.iloc[:3], again.iloc[3:]):
            pd.testing.assert_frame_equal(other, q, check_exact=True)
        prefix, _ = m.fit_predict(train, test.iloc[:1], year=2021)
        pd.testing.assert_frame_equal(prefix, q.iloc[:1], check_exact=True)

    def test_chronological_boundaries_and_invalid_inputs(self):
        train, test = sample()
        for invalid in (
            train.assign(date="2019-12-31"),
            train.assign(date="2020-10-01"),
            train.assign(n_long_net=np.inf),
            train.assign(n_short_net=np.nan),
            train.assign(d=0),
            train.assign(pts=10.1),
            train.assign(x_price_30m=np.nan),
            pd.concat([train, train[["pts"]]], axis=1),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(invalid, test, year=2021)
        for day in ("2020-09-30", "2022-01-01", None):
            with self.assertRaises(ValueError):
                m.fit_predict(train, test.assign(date=day), year=2021)
        empty, audit = m.fit_predict(train, test.iloc[:0], year=2021)
        self.assertTrue(empty.empty)
        self.assertEqual(audit["scored"], 0)
