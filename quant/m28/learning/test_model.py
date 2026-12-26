"""Small offline regression tests. Run with python -m unittest <package>.learning.test_model"""

from __future__ import annotations

import json
import unittest
from dataclasses import replace

import numpy as np

from . import apply, explain, fit_next, fit_predict, make_panel, predict, review
from .features import CTX_D, CTX_U, ZONE_D, ZONE_U


def sample():
    rng = np.random.default_rng(2881)
    dates = []
    for year in (2009, 2010, 2011, 2012):
        base = np.datetime64(f"{year}-01-01")
        business = np.busday_offset(base, np.arange(110), roll="forward")
        dates.extend(int(str(d).replace("-", "")) for d in business)
    n = len(dates)
    drift = rng.choice([-0.00005, 0.00005], (n, 1))
    moves = rng.normal(0.0, 0.00035, (n, 390)) + drift
    close = 200.0 * np.exp(np.cumsum(moves, axis=1))
    opening = np.c_[np.full(n, 200.0), close[:, :-1]]
    v = rng.integers(100_000, 500_000, close.shape)
    bars = np.stack(
        [opening, np.maximum(close, opening) + 0.01, np.minimum(close, opening) - 0.01, close, v],
        axis=-1,
    )
    data = {"dates": np.array(dates), "bars": bars, "valid": np.ones_like(close, bool)}
    zones = {k: np.zeros_like(close) for k in (*ZONE_D, *ZONE_U)}
    context = {k: np.zeros_like(close) for k in (*CTX_D, *CTX_U)}
    zones["defense"] = np.tanh(close - 200.0)
    context["noise"] = np.clip(close - 200.0, -3.0, 3.0)
    return data, zones, context


class Learning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.zones, cls.context = sample()
        cls.panel = make_panel(cls.data, cls.zones, cls.context)
        cls.forecasts, cls.models = fit_predict(cls.panel, start=2012, end=2012)

    def test_history_and_gap(self):
        self.assertFalse(self.panel.valid[:20].any())
        self.assertTrue(self.panel.valid[20:].all())
        changed = {k: v.copy() for k, v in self.data.items()}
        changed["valid"][-1, 137] = False
        changed["bars"][-1, 137:, :4] *= 2.0
        altered = make_panel(changed, self.zones, self.context, labels=False)
        early = self.panel.times < 137
        self.assertFalse(altered.valid[-1, ~early].any())
        for key in self.panel.features:
            np.testing.assert_array_equal(
                self.panel.features[key][-1, early], altered.features[key][-1, early]
            )
        np.testing.assert_array_equal(self.panel.risk[-1, early], altered.risk[-1, early])

    def test_no_current_year_labels(self):
        labels = self.panel.y.copy()
        labels[self.panel.dates >= 20120000] = 99.0
        new, models = fit_predict(replace(self.panel, y=labels), start=2012, end=2012)
        self.assertEqual(self.models, models)
        np.testing.assert_array_equal(new.raw, self.forecasts.raw)

    def test_fit_without_evaluation_tape(self):
        def prior(d):
            return {k: a[:330] for k, a in d.items()}

        history = make_panel(prior(self.data), prior(self.zones), prior(self.context))
        self.assertEqual(fit_next(history), self.models)
        with self.assertRaises(ValueError):
            fit_next(history, year=2011)

    def test_replay_with_no_outcomes(self):
        models = json.loads(json.dumps(self.models, allow_nan=False))
        view = replace(self.panel, y=None)
        reloaded = predict(view, models)
        np.testing.assert_array_equal(reloaded.raw, self.forecasts.raw)
        np.testing.assert_array_equal(reloaded.gross, self.forecasts.gross)
        o, ctl = apply(view, reloaded, "fixed", calibrated=False)
        self.assertFalse(ctl)
        self.assertGreater(len(o), 0)
        self.assertTrue((o.forecast > o.cost_est).all())
        for row in o.iloc[[0, -1]].itertuples():
            quote = explain(view, models, row.day, row.t)
            self.assertEqual(quote["proposal"], row.side)
            self.assertAlmostEqual(quote["gross"], row.forecast)
            total = quote["intercept"] + sum(q["contribution"] for q in quote["attribution"])
            self.assertAlmostEqual(total, row.forecast)
            self.assertAlmostEqual(quote["static90"]["p_net"], row.static90_p_net)

    def test_review_information_boundary(self):
        data = {k: v.copy() for k, v in self.data.items()}
        data["bars"][-1, 155:, :4] *= 1.4
        altered = make_panel(data, self.zones, self.context, labels=False)
        for after in (45, 90):
            state = review.states(self.data, self.panel, after=after)
            models = review.fit_reviews(self.panel, state, first=2012, last=2012)
            truth = review.decisions(self.panel, state, models)
            other = review.states(data, altered, after=after, labels=False)
            trial = review.decisions(altered, other, models)
            mask = self.panel.times + after < 155
            self.assertTrue(np.isfinite(truth[-1, mask]).any())
            np.testing.assert_array_equal(truth[-1, mask], trial[-1, mask])

    def test_invalid_data_and_model(self):
        data = dict(self.data)
        data["dates"] = data["dates"][::-1]
        with self.assertRaises(ValueError):
            make_panel(data, self.zones, self.context)
        saved = self.models["2012"]
        invalid = {"2012": dict(saved, training_last=20120131)}
        with self.assertRaises(ValueError):
            predict(self.panel, invalid)
        with self.assertRaises(ValueError):
            explain(self.panel, self.models, 335, t=16)


if __name__ == "__main__":
    unittest.main()
