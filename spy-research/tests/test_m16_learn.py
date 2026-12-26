"""Causality, matched targets and scalar reconstruction of V16 trees."""

import json
import math
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m16_learn as m
    from tests.test_m15_learn import row


def example():
    # Feature blocks differ only on the final context input. Give the two
    # classes identical clocks and approach geometry on opposite dates.
    rows = []
    for date, outcome in [
        ("2020-01-06", -1),
        ("2020-01-07", 1),
        ("2021-01-06", 1),
        ("2021-01-07", -1),
    ]:
        for i in range(240 if date.startswith("2020") else 1):
            rows.append(row(date, s=5000 + i, outcome=outcome))
    visits = pd.DataFrame(rows)
    extra = visits[m.ID].copy()
    structure = extra.assign(**{k: 0.0 for k in m.STRUCTURE})
    context = extra.assign(**{k: 0.0 for k in m.CONTEXT})
    context[m.CONTEXT[-1]] = np.where(visits.date.str.endswith("06"), -1, 1)
    paths = extra.assign(
        wide_n_follow_reason="target",
        wide_n_fade_reason="stop",
        wide_n_follow_gross=25.0,
        wide_n_fade_gross=-10.0,
    )
    return visits, structure, context, paths


def scalar(record, features):
    value = record["base"]
    for tree in record["trees"]:
        node = tree[0]
        while len(node) > 1:
            k, threshold, left, right = node
            node = tree[left if features[k] <= threshold else right]
        value += node[0]
    return value


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    def test_common_component_rejection_timeout_and_censored_paths(self):
        frame = pd.DataFrame(
            dict(
                n_gross=[5, 0, 25, np.nan],
                n_split_reason=["time", "cancel", "gap", "unresolved"],
                q_result=["break", "expiry", "unknown", "reject"],
                wide_n_follow_reason=["target", "cancel", "stop", "unresolved"],
                wide_n_follow_gross=[20, 0, -110, np.nan],
                wide_n_fade_reason=["stop", "cancel", "gap", "target"],
                wide_n_fade_gross=[-10, 0, -20, 10],
            )
        )
        result = m._targets(frame, np.full(4, 10.0))
        np.testing.assert_allclose(result["early_direction"], [0.5, np.nan, 2.5, np.nan])
        np.testing.assert_allclose(result["wide_common"], [0.5, np.nan, -6.5, np.nan])
        np.testing.assert_allclose(result["wide_direction"], [1.5, np.nan, -4.5, np.nan])
        np.testing.assert_allclose(result["reject"], [0, 0, np.nan, 1])

    def test_decisions_include_shared_payoff_and_ties(self):
        side = m.decision([1, -1, -1, -1, 1, 1], [0, 0, -8, 3, 10, 0], [3.72, 5, 10, -1, 0, -4])
        np.testing.assert_array_equal(side, [0, -1, 0, 1, 0, -1])
        with self.assertRaises(ValueError):
            m.decision([1], [0], [np.nan])

    def test_input_population_and_feature_checks(self):
        visits, h, c, paths = example()
        baseline = m.panel(visits, h, c, paths)
        other = m.panel(visits, h[::-1], c[::-1], paths[::-1])
        pd.testing.assert_frame_equal(baseline, other)
        with self.assertRaises(ValueError):
            m.panel(visits, h[:-1], c, paths)
        with self.assertRaises(ValueError):
            m.panel(visits, h, c, pd.concat([paths[:-1], paths.iloc[:1]]))
        with self.assertRaises(ValueError):
            m._design(baseline, np.datetime64("2020-01-01"), np.datetime64("2021-01-01"))
        baseline.loc[0, m.STRUCTURE[0]] = np.nan
        with self.assertRaises(ValueError):
            m.forecasts(baseline)

    def test_fit_prior_only_and_check_export_against_scalar_predictions(self):
        panel = m.panel(*example())
        train = panel.iloc[:-2]
        live = panel.iloc[-2:]
        scores, records = m.fit_predict(train, live[m.INPUT], year=2021)
        models = json.loads(json.dumps(records, allow_nan=False))
        self.assertEqual([len(r["features"]) for r in models.values()], [11, 29, 39])
        self.assertEqual(scores.geometry_reject.nunique(), 1)
        self.assertEqual(scores.structure_reject.nunique(), 1)
        self.assertGreater(scores.full_reject.iloc[0], scores.full_reject.iloc[1])
        np.testing.assert_allclose(scores.early_full_common, 0)
        np.testing.assert_allclose(scores.wide_full_common, 7.5)
        np.testing.assert_allclose(scores.wide_full_direction, 17.5)
        _, x, risk = m._design(live, np.datetime64("2021-01-01"), np.datetime64("2022-01-01"))
        for name, spec in models.items():
            for key in m.TARGETS:
                model = spec[key]
                self.assertEqual(len(model["trees"]), 32)
                self.assertEqual(model["n"], 480)
                self.assertLess(model["latest"], "2021")
                for j, features in enumerate(x):
                    value = scalar(model, features)
                    if key == "reject":
                        expected = 1 / (1 + math.exp(-value))
                        field = name + "_reject"
                    else:
                        arm, what = key.split("_")
                        expected = value * risk[j]
                        field = f"{arm}_{name}_{what}"
                    self.assertAlmostEqual(scores[field].iloc[j], expected)
        altered = panel.copy()
        altered.loc[live.index, "n_gross"] = 1e5
        altered.loc[live.index, "q_result"] = "unknown"
        rescore, _ = m.forecasts(altered)
        pd.testing.assert_frame_equal(scores, rescore)

    def test_boundary_goes_left(self):
        record = dict(base=1.0, trees=[[[0, 1.0, 1, 2], [2.0], [3.0]]])
        np.testing.assert_array_equal(m.predict(record, [[1.0], [1.01]]), [3.0, 4.0])
