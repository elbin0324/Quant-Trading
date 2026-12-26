"""Independent weighted least squares and timing checks for Model 14."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m14_learn as m


def sample():
    # The first slot has one grid and two complete level observations. The
    # fourth pair is unresolved. Later slots have one observation apiece.
    a = pd.DataFrame(0.0, index=range(7), columns=[*m.FEATURES, *m.EVENTS]).assign(
        date=["2020-01-02"] * 6 + ["2020-12-31"],
        trigger=[1800, 1800, 3500, 3501, 3600, 5400, 1800],
        s=[np.nan, 1600, 3000, 3300, np.nan, np.nan, 1200],
        d=[np.nan, 1, -1, 1, np.nan, np.nan, -1],
        stage=[np.nan, 1, 2, 1, np.nan, np.nan, 1],
        pts=[10, 20, 8, 10, 10, 12, 10],
        n_long_net=[46.28, -53.72, 0, np.nan, -15, 41.28, -53.72],
        n_short_net=[-53.72, 46.28, 0, 40, -15, -48.72, 46.28],
        f_sin=[0, 0, 0.75, 0.5, 0.5, -0.125, 0],
        f_cash=[-1, -1, 1, -1, 2, -1, 0],
        f_attack=[0, 1, -1, 1, 0, 0, -1],
        f_sweep=[0, 0, -1, 1, 0, 0, 1],
    )
    test = a.loc[[1, 2, 2], ["date", *m.FEATURES, *m.EVENTS]].copy()
    test["date"] = ["2021-01-01", "2021-12-31", "2021-12-31"]
    return a[m.TRAIN], test


@unittest.skipUnless(RESEARCH, "research dependencies")
class ProtectedDirection(unittest.TestCase):
    def test_reconstruct_all_three_fits_using_augmented_least_squares(self):
        train, test = sample()
        pred, record = m.fit_predict(train, test, year=2021)
        self.assertTrue(pred.index.equals(test.index))
        fit = json.loads(json.dumps(record, allow_nan=False))
        self.assertEqual(fit["cutoff"], "2021-01-01")
        self.assertEqual((fit["first"], fit["latest"]), ("2020-01-02", "2020-12-31"))
        self.assertEqual((fit["input_n"], fit["n"], fit["unresolved"], fit["ties"]), (7, 6, 1, 2))
        self.assertEqual((fit["days"], fit["months"], fit["slots"], fit["scored"]), (2, 2, 4, 3))
        self.assertEqual((fit["slot_seconds"], fit["horizon_seconds"]), (1800, 7200))
        self.assertEqual((fit["penalty"], fit["weight"]), (1600, 1))
        self.assertAlmostEqual(fit["sources"]["grid"]["weight"], 7 / 12)
        self.assertAlmostEqual(fit["sources"]["events"]["weight"], 5 / 12)
        self.assertEqual(fit["sources"]["events"]["unresolved"], 1)
        self.assertEqual(fit["features"], ["const", *m.FEATURES, *m.EVENTS])
        self.assertEqual(fit["market_features"], ["const", *m.FEATURES])
        self.assertEqual(fit["clock_features"], ["const", *m.CLOCK])
        known = train.drop(index=3).assign(const=1.0)
        y = np.array([1, -0.5, 0, 0, 0.75, -1])
        w = np.array([1 / 12] * 3 + [1 / 4] * 3)
        design = known[fit["features"]].to_numpy()
        np.testing.assert_allclose(fit["xtwx"], design.T @ np.diag(w) @ design)
        np.testing.assert_allclose(fit["xtwy"], design.T @ (w * y))
        self.assertAlmostEqual(fit["ytwy"], y @ (w * y))
        for prefix, field in (("", "signed_r"), ("market_", "market_r"), ("clock_", "clock_r")):
            terms = fit[prefix + "features"]
            x = np.sqrt(w[:, None]) * known[terms].to_numpy()
            a = np.vstack((x, 40 * np.eye(len(terms))))
            b = np.r_[np.sqrt(w) * y, np.zeros(len(terms))]
            coef = np.linalg.lstsq(a, b, rcond=None)[0]
            np.testing.assert_allclose(fit[prefix + "coef"], coef, atol=1e-14)
            expected = test.assign(const=1.0)[terms].to_numpy() @ coef
            np.testing.assert_allclose(pred[field], expected, atol=1e-14)
            singular = np.linalg.svd(x, compute_uv=False)
            df = np.sum(singular**2 / (singular**2 + 1600))
            self.assertAlmostEqual(fit[prefix + "effective_df"], df)

    def test_signed_long_orientation_risk_scale_and_zero_controls(self):
        train, test = sample()
        train = train.loc[[1, 2]].copy()
        train[[*m.FEATURES, *m.EVENTS]] = 0.0
        train["f_attack"] = train.d
        train["n_long_net"] = [100, -40]
        train["n_short_net"] = [-100, 40]
        pred, _ = m.fit_predict(train, test, year=2021)
        np.testing.assert_allclose(pred.signed_r, test.f_attack * 0.25 / 1600.25)
        np.testing.assert_array_equal(pred[["market_r", "clock_r"]].to_numpy(), 0)
        train[m.OUTCOMES] += 27
        changed, _ = m.fit_predict(train, test, year=2021)
        pd.testing.assert_frame_equal(pred, changed, check_exact=True)
        train[m.OUTCOMES] = 0.0
        zero, fit = m.fit_predict(train, test, year=2021)
        self.assertEqual((fit["ties"], fit["weight"]), (2, 0.25))
        np.testing.assert_array_equal(zero.to_numpy(), 0)

    def test_ignores_future_labels_and_preserves_scoring_prefix(self):
        train, test = sample()
        original, _ = m.fit_predict(train, test, year=2021)
        dirty = test.assign(n_long_net=np.inf, n_short_net=-1e9, s=-1, d=0, z_short_net=np.nan)
        more = pd.concat([dirty, test.assign(f_cash=100)])
        again, _ = m.fit_predict(train.assign(z_long_net=1e10), more, year=2021)
        pd.testing.assert_frame_equal(original, again.iloc[:3], check_exact=True)
        first, _ = m.fit_predict(train, dirty.iloc[:1], year=2021)
        pd.testing.assert_frame_equal(first, original.iloc[:1], check_exact=True)
        empty, fit = m.fit_predict(train, test.iloc[:0], year=2021)
        self.assertTrue(empty.empty)
        self.assertEqual(fit["scored"], 0)

    def test_calendar_identity_and_values(self):
        train, test = sample()
        for bad in (
            train.assign(date="2021-01-01"),
            train.assign(date="2019-12-31"),
            train.assign(pts=10.1),
            train.assign(pts=7.75),
            train.assign(n_long_net=np.inf),
            train.assign(n_short_net=np.nan),
            train.assign(trigger=-1),
            train.assign(s=train.trigger + 1),
            train.assign(f_sweep=1),
            train.assign(f_attack=0),
            train.assign(stage=0),
            pd.concat([train, train.iloc[:1]]),
            pd.concat([train, train[["pts"]]], axis=1),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(bad, test, year=2021)
        for bad in (
            test.assign(date="2020-12-31"),
            test.assign(date="2022-01-01"),
            test.assign(date=None),
            test.assign(f_sin=np.nan),
            test.assign(f_cash=np.inf),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(train, bad, year=2021)
