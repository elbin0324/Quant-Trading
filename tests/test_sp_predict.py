import json
import unittest
from copy import deepcopy
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    from sklearn.ensemble import ExtraTreesRegressor
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler

    from quant.sp_predict import fit, predict


@unittest.skipUnless(RESEARCH, "install the optional research dependencies")
class FrozenRegressors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(702)
        cls.names = ["move", "time", "distance", "flag", "constant"]
        train = rng.normal(size=(7500, 5))
        train[:, 1] = train[:, 1] * 30 + 120
        train[:, 3] = train[:, 3] > 0
        train[:, 4] = 7
        y = 14 * train[:, 0] + 8 * (train[:, 2] > 0) - 6 * train[:, 3]
        y[::17], y[1::17] = 200, -250
        original = y.copy()
        cls.model = json.loads(json.dumps(fit(train, y, cls.names), allow_nan=False))
        np.testing.assert_array_equal(y, original)

        cls.scaler = StandardScaler().fit(train)
        z = cls.scaler.transform(train)
        clipped = np.clip(original, -30, 30)
        cls.ridge = Ridge(alpha=0.01 * len(z)).fit(z, clipped)
        cls.forest = ExtraTreesRegressor(
            n_estimators=64,
            max_depth=6,
            min_samples_leaf=300,
            random_state=37517,
            n_jobs=2,
        ).fit(z, clipped)
        # A noncontiguous, shifted matrix crosses several prediction batches.
        cls.holdout = rng.normal(size=(4099, 10))[:, ::2]
        cls.holdout[:, 0] += 3
        cls.holdout[:, 1] = cls.holdout[:, 1] * 10 + 225
        cls.holdout[:, 3] = cls.holdout[:, 3] > 0
        cls.holdout[:, 4] = 7

    def test_json_coefficients_scale_and_feature_order(self):
        m = self.model
        self.assertEqual(m["features"], self.names)
        self.assertEqual(len(m["trees"]), 64)
        np.testing.assert_allclose(m["mean"], self.scaler.mean_)
        np.testing.assert_allclose(m["scale"], self.scaler.scale_)
        self.assertEqual(m["scale"][-1], 1.0)
        np.testing.assert_allclose(m["coef"], self.ridge.coef_, atol=1e-11)
        self.assertAlmostEqual(m["intercept"], self.ridge.intercept_)
        np.testing.assert_allclose(m["importances"], self.forest.feature_importances_)

    def test_unseen_predictions_match_sklearn_across_batches_without_capping(self):
        z = self.scaler.transform(self.holdout)
        reference = (self.ridge.predict(z) + self.forest.predict(z)) / 2
        actual = predict(self.model, self.holdout)
        self.assertEqual(actual.shape, (4099,))
        self.assertEqual(actual.dtype, np.float64)
        self.assertGreater(actual.max(), 30)
        np.testing.assert_allclose(actual, reference, rtol=1e-11, atol=1e-11)
        np.testing.assert_allclose(predict(self.model, self.holdout[-1:]), reference[-1:])
        self.assertEqual(predict(self.model, self.holdout[:0]).shape, (0,))

    def test_single_leaf_constant_target_and_float32_split_tie(self):
        m = fit(np.ones((5, 1)), np.full(5, -200.0), ["only"])
        np.testing.assert_allclose(predict(m, np.ones((3, 1))), -30)
        self.assertEqual(m["importances"], [0])
        # Use a hand-set root and two constant subtrees. The first value
        # above the threshold in float64 still rounds to a tie in float32.
        m.update(mean=[0.0], intercept=0.0)
        for tree in m["trees"]:
            tree["threshold"][0] = 0.5
            tree["value"] = [-2.0] * 32 + [4.0] * 32
        x = np.array([[0.5], [np.nextafter(0.5, np.inf)], [0.500001]])
        np.testing.assert_array_equal(predict(m, x), [-1.0, -1.0, 2.0])

    def test_fit_checks_its_own_export(self):
        with patch("quant.sp_predict.predict", return_value=np.zeros(4)):
            with self.assertRaisesRegex(RuntimeError, "disagree"):
                fit(np.ones((4, 1)), np.ones(4), ["x"])

    def test_reject_bad_inputs_and_incompatible_models(self):
        for x, y, names in (
            (np.empty((0, 1)), [], ["a"]),
            ([[1, 2]], [3], ["a", "a"]),
            ([[1]], [np.nan], ["a"]),
            ([[1]], [[1]], ["a"]),
            ([[np.inf]], [1], ["a"]),
            ([[1]], [1], []),
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                fit(x, y, names)
        for x in (np.ones(5), np.ones((1, 4)), np.full((1, 5), np.nan)):
            with self.assertRaises(ValueError):
                predict(self.model, x)
        corrupt = deepcopy(self.model)
        corrupt["trees"][0]["feature"][0] = -1
        for m in (
            corrupt,
            dict(self.model, version="unknown"),
            dict(self.model, scale=[0] * 5),
            dict(self.model, trees=[]),
            dict(self.model, intercept=np.inf),
        ):
            with self.assertRaises(ValueError):
                predict(m, self.holdout)
