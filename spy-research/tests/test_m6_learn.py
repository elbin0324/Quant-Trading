"""Synthetic joint-plan labels and temporal isolation checks."""

import json
import pickle
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "scipy", "threadpoolctl"))

if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m6_learn as m
    from tools import m6_accuracy as accuracy


def contacts(day, seed, n):
    rng = np.random.default_rng(seed)
    a, b = rng.uniform(-1, 1, size=(2, n))
    x = pd.DataFrame(dict(date=day, s=np.arange(n) * 3, x_b=b, x_a=a, gross=100 * b))
    x.index = 23 + 5 * np.arange(n)
    y = pd.DataFrame(
        {
            "touch": 15 * a - 4,
            "delay": -15 * a - 4,
            "reject": np.where(a > 0, 6, 0),
            "sweep": 12 * a * b - 3,
            "break": 10 * (abs(a) > 0.5) - 6,
            "retest": np.zeros(n),
        },
        index=x.index,
    )
    return x, y


@unittest.skipUnless(RESEARCH, "requires research extra")
class JointPlanTests(unittest.TestCase):
    def test_held_out_interactions_and_independent_replay(self):
        x, y = contacts("2020-03-02", 63, 3000)
        model = m.fit(x, y, "2020-07-01")
        self.assertEqual(model["features"], ["x_a", "x_b"])
        self.assertEqual(model["trained_through"], "2020-03-02")
        valid, actual = contacts("2020-08-03", 64, 600)
        scores = m.raw(model, valid)
        self.assertEqual(list(scores), m.RAW)
        self.assertTrue(scores.index.equals(valid.index))
        self.assertGreater(scores.ridge_touch.corr(actual.touch), 0.99)
        self.assertGreater(scores.ridge_delay.corr(actual.delay), 0.99)
        self.assertGreater(scores.trees_sweep.corr(actual.sweep), 0.7)
        self.assertLess(abs(scores.ridge_sweep.corr(actual.sweep)), 0.15)
        np.testing.assert_allclose(scores.mean_reject, y.reject.mean())
        np.testing.assert_array_equal(scores.filter(like="_retest"), 0)

        saved = pickle.loads(pickle.dumps(model))
        pd.testing.assert_frame_equal(m.raw(saved, valid.assign(gross=np.nan)), scores)
        single = valid.iloc[[12]][model["features"]]
        pd.testing.assert_frame_equal(m.raw(saved, single), scores.iloc[[12]])
        past = scores.assign(date=valid.date, s=valid.s, asof=model["asof"])
        cal = m.calibrate(past, actual, "2021-01-01")
        self.assertGreater(cal["plans"]["sweep"]["beta"][1], 0)
        next_fit = m.fit(valid, actual, "2021-01-01")
        future, _ = contacts("2021-01-04", 65, 15)
        pred = m.predict(json.loads(json.dumps(cal, allow_nan=False)), m.raw(next_fit, future))
        self.assertEqual(list(pred), list(m.PLANS))
        self.assertTrue(pred.index.equals(future.index))
        self.assertTrue(np.isfinite(pred).all().all())

    def test_skips_are_zero_and_unresolved_is_plan_specific(self):
        x, y = contacts("2020-06-01", 99, 4)
        x[["x_a", "x_b"]] = 1
        y["reject"] = [0.0, 0.0, -120.0, 20.0]
        y["break"] = [0.0, 0.0, -120.0, np.nan]
        model = m.fit(x, y, "2020-07-01")
        self.assertEqual(model["plans"]["break"]["n_train"], 3)
        self.assertEqual(model["plans"]["reject"]["n_train"], 4)
        new = x.assign(date="2020-07-02")
        scores = m.raw(model, new)
        np.testing.assert_allclose(scores.filter(like="_reject"), -25)
        np.testing.assert_allclose(scores.filter(like="_break"), -40)
        past = scores.assign(date=new.date, s=new.s, asof=model["asof"])
        cal = m.calibrate(past, y, "2021-01-01")
        self.assertEqual(cal["plans"]["break"]["n_train"], 3)
        self.assertEqual(cal["plans"]["reject"]["n_train"], 4)
        # No evidence for either deviation leaves a negative expected net intact.
        np.testing.assert_allclose(m.predict(cal, scores).reject, -25)

    def test_weight_depends_only_on_calendar_age(self):
        x, y = contacts("2022-01-01", 44, 50)
        x.iloc[0, 0] = "2020-01-02"
        asof = "2022-01-02"
        _, w, _ = m._history(x, y, asof)
        _, first, _ = m._history(x.iloc[:1], y.iloc[:1], asof)
        self.assertEqual(first[0], w[0])
        np.testing.assert_allclose(w[1:], 2 * w[0])
        model = m.fit(x, y, asof)
        first_score = m.raw(model, x.iloc[:1].assign(date=asof))
        self.assertAlmostEqual(first_score.mean_touch.iloc[0], np.average(y.touch, weights=w))

    def test_calibration_uses_fold_means_and_the_simplex_edges(self):
        # Orthogonal OOF deviations atop alternating, different prior baselines.
        a = np.tile([20, -20, 20, -20], 30)
        b = np.tile([10, 10, -10, -10], 30)
        base = np.repeat([-40.0, 15.0], 60)
        past = pd.DataFrame(
            dict(
                date=np.repeat(["2020-08-01", "2021-02-01"], 60),
                asof=np.repeat(["2020-07-01", "2021-01-01"], 60),
                s=np.arange(len(a)),
            )
        )
        y = pd.DataFrame(index=past.index)
        for plan in m.PLANS:
            past["mean_" + plan] = base
            past["ridge_" + plan] = base + a
            past["trees_" + plan] = base + b
            y[plan] = base + 0.5 * a + 0.25 * b
        y["delay"] = base - a - b
        y["reject"] = base + a + b
        cal = m.calibrate(past, y, "2021-07-01")
        w = np.exp2((pd.to_datetime(past.date) - pd.Timestamp("2021-07-01")).dt.days / 730)
        u, v = w @ (a**2), w @ (b**2)
        expected = [0.5 * u / (u + 3600), 0.25 * v / (v + 3600)]
        np.testing.assert_allclose(cal["plans"]["touch"]["beta"], expected)
        np.testing.assert_allclose(cal["plans"]["delay"]["beta"], 0)
        share = (u + 3600) / (u + v + 7200)
        np.testing.assert_allclose(cal["plans"]["reject"]["beta"], [share, 1 - share])
        scores = m.predict(cal, past[m.RAW])
        np.testing.assert_allclose(scores.touch, base + expected[0] * a + expected[1] * b)
        np.testing.assert_allclose(scores.delay, base)

    def test_boundaries_and_bad_labels_fail_closed(self):
        x, y = contacts("2020-08-01", 22, 10)
        q = "2021-01-01"
        for bad in (
            x.assign(date=q),
            x.assign(x_a=np.nan),
            x.assign(s=1),
            x.iloc[::-1].reset_index(drop=True).set_axis(x.index),
        ):
            with self.assertRaises(ValueError):
                m.fit(bad, y, q)
        for bad in (y.iloc[::-1], y.assign(delay=np.inf), y.assign(delay=np.nan)):
            with self.assertRaises(ValueError):
                m.fit(x, bad, q)
        model = m.fit(x, y, q)
        with self.assertRaises(ValueError):
            m.raw(model, x)
        past = m.raw(model, x.assign(date=q)).assign(date=q, s=x.s, asof=q)
        with self.assertRaises(ValueError):
            m.calibrate(past, y, q)
        with self.assertRaises(ValueError):
            m.calibrate(past.assign(asof="2021-01-02"), y, "2021-07-01")
        cal = m.calibrate(past, y, "2021-07-01")
        with self.assertRaises(ValueError):
            m.predict(cal, past)
        cal["plans"]["touch"]["beta"] = [0.9, 0.5]
        with self.assertRaises(ValueError):
            m.predict(cal, past[m.RAW])


@unittest.skipUnless(RESEARCH, "requires research extra")
class AllContactsTests(unittest.TestCase):
    def test_paired_error_and_choice_on_untriggered_and_unresolved_paths(self):
        rows = pd.DataFrame(-2.0, index=range(4), columns=accuracy.COLUMNS)
        rows["date"] = ["2021-01-04"] * 3 + ["2021-02-01"]
        rows["s"] = [1, 2, 3, 1]
        # In a six-way tie the mean rule chooses touch. EV prefers reject.
        rows["y_touch"] = -1.0
        rows["y_reject"] = [0.0, 5.0, np.nan, -5.0]
        rows["ev_reject"] = [-1.0, 5.0, 10.0, 1.0]
        result = accuracy.compare(rows)
        json.dumps(result, allow_nan=False)
        reject = result["plans"]["reject"]
        self.assertEqual((reject["resolved"], reject["zero_net"]), (3, 1))
        self.assertEqual(reject["positive_forecasts"], 3)
        gain = reject["mse_gain_vs_mean_usd2"]["ev"]
        self.assertAlmostEqual(gain["estimate"], (3 + 49 - 27) / 3)
        self.assertEqual(gain["ci95"], [-27, 26])
        self.assertEqual(result["plans"]["touch"]["resolved"], 4)
        self.assertIsNone(result["plans"]["touch"]["adjustment_slope"])
        self.assertEqual(result["forced"]["paired"], 3)
        self.assertEqual(result["forced"]["ev_minus_mean_usd"]["estimate"], 1.0)
        self.assertEqual(result["with_cash"]["selected"], dict(ev=3, mean=0))
        self.assertEqual(result["with_cash"]["ev_minus_mean_usd"]["estimate"], 0.0)
        for bad in (pd.concat([rows, rows]), rows.assign(ev_delay=np.nan)):
            with self.assertRaises(ValueError):
                accuracy.compare(bad)
