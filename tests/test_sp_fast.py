"""Synthetic comparisons of portable models, exposure algebra and evaluation gates."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant import sp_fast
    from quant.sp500 import TEST, render
    from quant.sp_evaluate import paired_mse


@unittest.skipUnless(RESEARCH, "Requires research extras")
class Fast(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(78)
        self.x = self.rng.normal(size=(2500, 4))
        self.y = self.rng.normal(size=2500)
        self.names = list("abcd")
        self.fit = sp_fast.fit(self.x, self.y, self.names)

    def test_independent_ols_penalty_and_clip(self):
        from sklearn.linear_model import Ridge

        x = self.x.copy()
        x[1, 1] = 800
        self.y[0] = 1e6
        model = sp_fast.fit(x, self.y, self.names)
        mu = x.mean(axis=0)
        sd = x.std(axis=0)
        independent = Ridge(alpha=0.01 * len(x)).fit(
            np.clip((x - mu) / sd, -5, 5), np.clip(self.y, -4, 4)
        )
        holdout = self.rng.normal(size=(100, 4)) * 10
        sigma = np.arange(100) + 1.0
        score = sp_fast.predict(json.loads(json.dumps(model)), holdout, sigma)
        np.testing.assert_allclose(
            score, independent.predict(np.clip((holdout - mu) / sd, -5, 5)) * sigma, atol=1e-10
        )

    def test_attribution_reconciles(self):
        matrix = np.column_stack([np.array([2100, 2190]), np.ones((2, 6)), self.x[:2]])
        panel = (np.array(["2025-02-03"] * 2), matrix, [[k] for k in self.names], {})
        model = sp_fast.NAMES[-1]
        forecast = sp_fast.predict(self.fit, self.x[:2], np.ones(2))[-1]
        tr = dict(model=model, date="2025-02-03", time="10:06:30", forecast_bp=forecast)
        rows = sp_fast.explain(panel, {model: self.fit}, [tr])
        self.assertAlmostEqual(
            rows[0]["gamma_bp"],
            self.fit["coef"][3] * (matrix[1, -1] - self.fit["mean"][3]) / self.fit["scale"][3],
        )
        with self.assertRaises(ValueError):
            sp_fast.explain(panel, {model: self.fit}, [tr | {"forecast_bp": forecast + 1}])

    def test_reject_bad_inputs(self):
        with self.assertRaises(ValueError):
            sp_fast.predict(self.fit, self.x, np.zeros(len(self.x)))
        self.x[0, 1] = np.nan
        with self.assertRaises(ValueError):
            sp_fast.fit(self.x, self.y, self.names)

    def test_constant_cash_blocks(self):
        np.testing.assert_allclose(paired_mse(np.array(TEST), np.full(744, 1.23)), [1.23, 1.23])

    def test_html_escapes_payload(self):
        payload = {"value": "</script>literal"}
        self.assertNotIn("</script>literal", render(payload))
        self.assertNotIn("__PAYLOAD__", render(payload))
