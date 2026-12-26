"""Synthetic tests for direct net forecasts, export and temporal isolation."""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "sklearn", "threadpoolctl"))

if RESEARCH:
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingRegressor
    from threadpoolctl import threadpool_limits

    from quant import m4_learner as m


def panel():
    rng = np.random.default_rng(313)
    rows = []
    for month in ("2020-01", "2020-07", "2021-01", "2021-07"):
        for day in range(1, 13):
            for i in range(25):
                x, v = rng.normal(size=2)
                for plan in ("clock", "scalp"):
                    if plan == "scalp" and i % 3 == 2:
                        continue
                    clock = plan == "clock"
                    rows.append(
                        dict(
                            date=f"{month}-{day:02}",
                            s=360 * i,
                            plan=plan,
                            x_atr=1.5,
                            x_pressure=x,
                            x_context=v,
                            mark=5000,
                            stop=4995 if clock else 4998,
                            target=np.nan if clock else 5003.5,
                            horizon=3600 if clock else 480,
                            net=(20 if clock else 10) * (x + 0.4 * (v > 0)) - 4.0,
                            reason="time",
                        )
                    )
    frame = pd.DataFrame(rows)
    frame.index = 13 + np.arange(len(frame)) * 7
    return frame


@unittest.skipUnless(RESEARCH, "requires research extra")
class ConditionalNet(unittest.TestCase):
    def test_half_year_isolation_and_export(self):
        frame = panel()
        a, b = "2021-01-01", "2021-07-01"
        models = {}
        predictions = m.predict(frame, [a, b], models=models)
        self.assertTrue(predictions.index.equals(frame.index))
        self.assertTrue(predictions[frame.date < a].isna().all().all())
        self.assertTrue(np.isfinite(predictions[frame.date >= a]).all().all())
        self.assertEqual(models[a]["trained_through"], "2020-07-12")
        self.assertEqual(models[b]["trained_through"], "2021-01-12")
        self.assertEqual(models[b]["n_events"], 900)
        self.assertEqual(models[b]["plans"]["clock"]["calibration"]["n_sessions"], 24)

        # The second fit must reconstruct all earlier forecasts even if the
        # first prediction interval is omitted from the requested output.
        later = {}
        only_b = m.predict(frame, [b], models=later)
        self.assertEqual(later[b], models[b])
        self.assertTrue(only_b[frame.date < b].isna().all().all())
        pd.testing.assert_frame_equal(only_b[frame.date >= b], predictions[frame.date >= b])

        saved = json.loads(json.dumps(models[b], allow_nan=False))
        test = frame[frame.date >= b].drop(columns=["date", "s", "net", "reason"])
        pd.testing.assert_frame_equal(m.score_many(saved, test), only_b.loc[test.index])
        for i in (0, 1, -1):
            pd.testing.assert_frame_equal(
                m.score_many(saved, test.iloc[[i]]), only_b.loc[test.index[[i]]]
            )

        # Outcomes in a prediction half cannot affect its fit or any forecast.
        changed = frame.copy()
        changed.loc[frame.date >= a, "net"] *= -1
        revised = {}
        after = m.predict(changed, [a, b], models=revised)
        self.assertEqual(models[a], revised[a])
        pd.testing.assert_frame_equal(after[frame.date < b], predictions[frame.date < b])
        self.assertNotEqual(models[b], revised[b])
        self.assertGreater(only_b.loc[test.index, "score"].corr(test.x_pressure), 0.8)

    def test_cancellations_losses_and_unresolved_labels(self):
        f = panel().iloc[:1].copy()
        f = pd.concat([f] * 6, ignore_index=True)
        f["date"] = ["2020-01-01"] * 4 + ["2021-01-01"] * 2
        f["s"] = [1, 2, 3, 4, 1, 2]
        f["net"] = [0.0, -500.0, 20.0, np.nan, np.nan, 0.0]
        f["reason"] = ["cancel", "gap", "time", "unresolved", "unresolved", "cancel"]
        models = {}
        p = m.predict(f, ["2021-01-01"], models=models)
        model = models["2021-01-01"]
        self.assertEqual(model["n_train"], 3)
        # The full gap enters both the dollar mean and downside moment.
        np.testing.assert_allclose(p.iloc[-2:][["score", "raw"]], -160.0)
        np.testing.assert_allclose(p.uncertainty.iloc[-2:], np.sqrt(500**2 / 3))
        f.loc[f.reason == "unresolved", "net"] = 99999
        pd.testing.assert_frame_equal(m.predict(f, ["2021-01-01"]), p)

    def test_geometry_and_cluster_weights(self):
        f = panel().iloc[:4].copy()
        f["s"] = [0, 0, 400, 1800]
        day, event, first, weight = m._groups(f)
        np.testing.assert_array_equal(day, 0)
        np.testing.assert_array_equal(first, [0, 2, 3])
        np.testing.assert_array_equal(event, [0, 0, 1, 2])
        np.testing.assert_allclose(weight, [0.5, 0.5, 1.0, np.sqrt(2)] / np.sqrt(6))
        f["x_atr"] = [3, 4, 0.01, 1]
        scale, extra = m._geometry(f)
        sigma = 5 * 3 * np.sqrt(np.pi / 8 * 60)
        self.assertAlmostEqual(scale[0], np.sqrt(25 * sigma))
        self.assertAlmostEqual(scale[1], np.sqrt(10 * 17.5))
        self.assertAlmostEqual(scale[2], 5)
        self.assertAlmostEqual(scale[3], 5 * np.sqrt(np.pi))
        self.assertEqual(extra[0, 2], 0)
        self.assertEqual(extra[1, 2], 1.75)
        f["stop"] = 2 * f.mark - f.stop
        f["target"] = 2 * f.mark - f.target
        np.testing.assert_array_equal(m._geometry(f)[0], scale)

    def test_calibration_shrinks_dollar_slope_with_session_clusters(self):
        f = panel().iloc[:4].copy()
        f["plan"] = "same"
        f["date"] = ["a", "a", "b", "b"]
        f["s"] = [0, 1, 0, 1]
        f["net"] = [0, 2, 1, 1]
        records = {}
        raw = np.array([1, 3, 1, 3], float)
        m._record(records, f, raw)
        # The two equally weighted dates have slopes 1 and 0.
        fitted = m._calibration(records["same"])
        self.assertAlmostEqual(fitted["slope"], 0.5)
        self.assertAlmostEqual(fitted["slope_se"], 0.5)
        self.assertAlmostEqual(fitted["multiplier"], 0.25)
        # A new fold with a different nominal mean must not create slope.
        f["net"] += 200
        f["date"] = ["c", "c", "d", "d"]
        m._record(records, f, raw + 100)
        self.assertAlmostEqual(m._calibration(records["same"])["slope"], 0.5)
        for sign, expected in ((-1, 0), (1, 1)):
            self.assertEqual(
                m._calibration([np.array([[2 * sign, 1]] * 2)])["multiplier"], expected
            )

    def test_shared_and_individual_ridge_match_explicit_design(self):
        f = panel().iloc[:120]
        _, event, first, w = m._groups(f)
        x = f[["x_pressure", "x_context"]].to_numpy()[first]
        scale, extra = m._geometry(f)
        net, plans = f.net.to_numpy(), f.plan.to_numpy()
        p, residual = m._ridge(x, extra, event, scale, net, w, plans, {})
        k = x.shape[1] + extra.shape[1]
        design = np.zeros((len(f), 3 * k))
        targets = np.empty((len(f), 2))
        for j, (name, params) in enumerate(p.items(), 1):
            take = plans == name
            z = m._standardize(np.column_stack((x[event[take]], extra[take])), params)
            design[take, :k] = design[take, j * k : (j + 1) * k] = z
            targets[take, 0] = (net[take] - params["base"]) / scale[take]
            loss = np.minimum(0, net[take]) / scale[take]
            targets[take, 1] = loss**2 - params["loss"]
        weights = np.sqrt(w[:, None] / w.sum())
        penalty = np.diag(np.sqrt(np.repeat([0.75, 1.0, 1.0], k)))
        z = np.vstack([weights * design, penalty])
        y = np.vstack([weights * targets, np.zeros((3 * k, 2))])
        beta = np.linalg.lstsq(z, y, rcond=None)[0]
        np.testing.assert_allclose(residual, targets[:, 0] - design @ beta[:, 0], atol=1e-12)
        for j, params in enumerate(p.values(), 1):
            np.testing.assert_allclose(
                params["coef"], beta[:k] + beta[j * k : (j + 1) * k], atol=1e-12
            )

    def test_exported_booster_matches_sklearn_at_splits(self):
        rng = np.random.default_rng(66)
        x = rng.normal(size=(1300, 8))
        y = x[:, 0] * x[:, 1] + x[:, 2] ** 2
        captured = []

        def estimator(**kwargs):
            captured.append(HistGradientBoostingRegressor(**kwargs))
            return captured[-1]

        with threadpool_limits(limits=1):
            with patch("sklearn.ensemble.HistGradientBoostingRegressor", estimator):
                boost = m._boost(x, y, rng.uniform(0.1, 1, len(x)))
            test = rng.normal(size=(300, x.shape[1]))
            for i, tree in enumerate(boost["trees"]):
                if tree[0][0] >= 0:
                    test[i, tree[0][0]] = tree[0][1]
            expected = captured[0].predict(test)
        self.assertGreater(expected.std(), 0.1)
        np.testing.assert_allclose(m._tree_scores(boost, test), expected, atol=1e-12)

    def test_malformed_inputs_fail(self):
        f = panel()
        with self.assertRaises(ValueError):
            m.predict(f.iloc[::-1], ["2021-01-01"])
        with self.assertRaises(ValueError):
            m.predict(f, ["2021-04-01"])
        with self.assertRaises(ValueError):
            m.predict(f.assign(net=np.inf), ["2021-01-01"])
        with self.assertRaises(ValueError):
            m.predict(f.assign(x_atr=0), ["2021-01-01"])


if __name__ == "__main__":
    unittest.main()
