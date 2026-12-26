"""Synthetic action-value tests with neither market data nor saved model files."""

import json
import math
import unittest
from copy import deepcopy
from importlib.util import find_spec
from unittest.mock import patch

from quant import m3_fit as m

RESEARCH = all(find_spec(k) for k in ("numpy", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingRegressor
    from threadpoolctl import threadpool_limits


def panel():
    rows, days = [], []
    for month in ("2020-01", "2020-04", "2020-07", "2020-10", "2021-01"):
        for d in range(1, 7):
            date = f"{month}-{d:02}"
            days.append(date)
            if d == 6:
                continue
            for i in range(30):
                m1, m2 = math.sin(i - d * 0.8), math.cos(i * 0.9 + d)
                for k in range(1 + i % 2):
                    x = dict(
                        direction=m1,
                        quick=k,
                        mem_count=i % 7,
                        mem_hits=m2,
                        mem_vol_average=2 * d,
                        mem_opt_proximity=d - 3,
                        vol_ratio=math.sin(i),
                        opt_level=2,
                    )
                    risk = 10 * (2 + k)
                    cost = 0 if i == 0 else 3.72
                    gross = risk * (0.2 * m1 + m1 * m2 + 0.15 * k) if cost else 0
                    rows.append(dict(date=date, s=500 * i, x=x, risk=risk, gross=gross, cost=cost))
    return rows, days


@unittest.skipUnless(RESEARCH, "requires research extra")
class ActionValue(unittest.TestCase):
    def setUp(self):
        self.rows, self.days = panel()
        self.q = "2021-01-01"

    def test_folds_are_expanding_and_prior_data_only(self):
        later = "2021-04-01"
        both = m.fit_range(self.rows, self.days, [self.q, later], variants=("full",))
        early = both[self.q]["full"]
        self.assertEqual(early["n_calibration"], 300)
        self.assertEqual(early["calibration_days"], 12)
        self.assertEqual(early["trained_through"], "2020-10-05")
        self.assertEqual(
            early["folds"],
            [
                dict(quarter="2020-07-01", train=450, scored=225, chosen=150),
                dict(quarter="2020-10-01", train=675, scored=225, chosen=150),
            ],
        )
        # Poison all post-cutoff data and make sure even their schema is ignored.
        early_rows = [r for r in self.rows if r["date"] < self.q]
        m._CACHE.clear()
        self.assertEqual(m.fit([{"date": self.q}] + early_rows, self.days, self.q), early)
        copy = m.fit(self.rows, self.days, self.q)
        copy["params"]["base"][0] = 1e5
        self.assertEqual(m.fit(self.rows, self.days, self.q), early)
        self.rows[-1]["gross"] += 60
        changed = m.fit_range(self.rows, self.days, [self.q, later], variants=("full",))
        self.assertEqual(changed[self.q], both[self.q])
        self.assertNotEqual(changed[later], both[later])

    def test_json_batch_and_single_event_parity_and_additivity(self):
        models = m.fit_all(self.rows, self.days, self.q)
        for variant, fit in models.items():
            model = json.loads(json.dumps(fit, allow_nan=False))
            self.assertEqual(model, fit)
            self.assertEqual(len(model["params"]["trees"]), 0 if variant == "linear" else 32)
            test = [dict(x=r["x"], risk=r["risk"]) for r in self.rows[-100:]]
            for row, prediction in zip(test, m.score_many(model, test), strict=True):
                self.assertEqual(prediction, m.score(model, **row))
                why = m.explain(model, **row)
                gross = why["baseline"] + math.fsum(why["contributions"].values())
                self.assertAlmostEqual(gross, prediction["gross"])
                self.assertAlmostEqual(gross - why["cost"], prediction["net"])
                self.assertAlmostEqual(prediction["net"] / row["risk"], prediction["rank"])
                self.assertEqual(
                    prediction["eligible"], prediction["ranked"] and prediction["net"] > 0
                )
                self.assertTrue(0 <= prediction["p_fill"] <= 1)
                self.assertAlmostEqual(prediction["p_fill"] * m.FEE, why["cost"])

    def test_packed_tree_values_reproduce_sklearn_predictions(self):
        rng = np.random.default_rng(714)
        x = rng.normal(size=(1200, 7))
        y = x[:, 1] ** 2 + np.sign(x[:, 2])
        filled = np.ones(len(y))
        weights = rng.uniform(0.5, 2, size=len(y))
        captured = []

        def estimator(**kwargs):
            captured.append(HistGradientBoostingRegressor(**kwargs))
            return captured[-1]

        with threadpool_limits(limits=1):
            with patch("sklearn.ensemble.HistGradientBoostingRegressor", estimator):
                tree = m._estimate(x, y, filled, weights, True)
            linear = m._estimate(x, y, filled, weights, False)
            test = rng.normal(size=(300, 7))
            for i, t in enumerate(tree["trees"]):
                if t[0][0] >= 0:
                    test[i, t[0][0]] = t[0][1]
            expected = m._batch(linear, test)[0] + captured[0].predict(test)
            actual, p = m._batch(tree, test)
        np.testing.assert_allclose(actual, expected, atol=1e-12)
        np.testing.assert_array_equal(p, 1)

    def test_ablations_remove_only_named_context(self):
        for variant, drop in (
            ("no_memory", {"mem_count", "mem_hits", "mem_vol_average", "mem_opt_proximity"}),
            ("count_only", {"mem_hits", "mem_vol_average", "mem_opt_proximity"}),
            ("no_context", {"mem_vol_average", "mem_opt_proximity", "vol_ratio", "opt_level"}),
            ("no_walls", {"mem_opt_proximity", "opt_level"}),
        ):
            model = m.fit(self.rows, self.days, self.q, variant=variant)
            altered = deepcopy(self.rows)
            for row in altered:
                for k in drop:
                    row["x"][k] += 61
            self.assertEqual(set(model["features"]), self.rows[0]["x"].keys() - drop)
            self.assertEqual(model, m.fit(altered, self.days, self.q, variant=variant))

    def test_weighting_cancellations_and_gross_gate(self):
        days = ["2020-01-02", "2020-07-02", "2020-10-02"]
        rows = []
        for d in days:
            # Three alternative fills at one time and a single canceled action
            # at another time. Each timestamp carries the same total weight.
            for i in range(4):
                rows.append(
                    dict(
                        date=d,
                        s=500 if i < 3 else 1000,
                        x={"one": 1},
                        risk=5,
                        gross=0,
                        cost=3.72 if i < 3 else 0,
                    )
                )
        model = m.fit(rows, days, self.q, variant="linear")
        self.assertEqual(model["n_calibration"], 4)
        self.assertEqual(model["cal_slope"], 0)
        p = m.score(model, {"one": 1}, 5)
        self.assertAlmostEqual(p["p_fill"], 0.5)
        self.assertAlmostEqual(p["net"], -1.86)
        self.assertFalse(p["eligible"])
        # First-quarter ties must choose the first simultaneous row and never
        # the action with best subsequent return. Isolate one calibration fold.
        rows = rows[:8]
        rows[5]["gross"] = 50
        model = m.fit(rows, days, self.q, variant="linear")
        self.assertEqual(model["cal_intercept"], 0)
        self.assertEqual(model["n_calibration"], 2)
        self.assertEqual(model["calibration_days"], 2)

    def test_calibration_reproduced_from_chosen_actions_only(self):
        days = ["2020-01-02", "2020-08-03", "2020-08-04"]
        # For x = ±1 and y = 1.2x the initial ridge slope is exactly one.
        rows = [
            dict(date=days[0], s=j, x={"signal": x}, risk=10, gross=12 * x, cost=3.72)
            for j, x in enumerate((-1, 1))
        ]
        predicted = np.array([-1, -0.5, 0, 0.5, 1])
        outcome = 0.8 * predicted + 0.2
        for j, (x, y) in enumerate(zip(predicted, outcome, strict=True)):
            d = days[1 if j == 0 else 2]
            # The lower-ranked alternatives all win 5R. Neither the payoff nor
            # the number of those alternatives should enter calibration.
            for k in range(1 + j % 3):
                rows.append(
                    dict(
                        date=d,
                        s=500 * j,
                        x={"signal": x - k},
                        risk=10,
                        gross=50 if k else 10 * y,
                        cost=3.72,
                    )
                )
        model = m.fit(rows, days, self.q, variant="linear")
        w = np.array([1, 0.5, 0.5, 0.5, 0.5])
        w /= w.mean()
        mean = np.average(predicted, weights=w)
        variance = sum(w * (predicted - mean) ** 2)
        slope = 0.8 * variance / (25 + variance)
        self.assertAlmostEqual(model["cal_slope"], slope)
        self.assertAlmostEqual(model["cal_intercept"], 0.2 + (0.8 - slope) * mean)
        self.assertEqual(model["n_calibration"], 5)

    def test_threshold_counts_earliest_signals_after_spacing(self):
        # Compare against scanning all unique cutoffs on independent daily clocks.
        rng = np.random.default_rng(13)
        time = np.unique(rng.integers(0, 10 * 86400, 140))
        rank = rng.integers(0, 5, len(time))
        rank[0:5] = 7
        time[:5] = [1, 2, 299, 300, 301]
        score, count = m._threshold(rank, time, 10)

        def accepted(cutoff):
            last, per_day = -300, [0] * 10
            for t, value in zip(time, rank):
                day = t // 86400
                if (
                    value >= cutoff
                    and (t - last >= 300 or day != last // 86400)
                    and per_day[day] < 3
                ):
                    last = t
                    per_day[day] += 1
            return sum(per_day)

        self.assertEqual(count, accepted(score))
        minimum = min(abs(accepted(r) - 10 * m.DAILY) for r in set(rank))
        self.assertEqual(abs(count - 10 * m.DAILY), minimum)

    def test_invalid_inputs_are_rejected(self):
        for k, v in (("risk", 0), ("cost", 0), ("cost", 6.22), ("gross", math.nan)):
            rows = self.rows.copy()
            rows[3] = {**rows[3], k: v}
            with self.assertRaises(ValueError):
                m.fit(rows, self.days, self.q, variant="linear")
        with self.assertRaises(ValueError):
            m.fit(self.rows, self.days, "2021-02-01")
        model = m.fit(self.rows, self.days, self.q, variant="linear")
        with self.assertRaises(ValueError):
            m.score(model, {}, 1)
        with self.assertRaises(ValueError):
            m.score_many(model, [{"x": self.rows[0]["x"], "risk": -1}])


if __name__ == "__main__":
    unittest.main()
