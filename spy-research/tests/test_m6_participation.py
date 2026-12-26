"""Synthetic checks for the fill-versus-payoff diagnostic."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "scipy", "threadpoolctl"))

if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m6_participation as p


def example():
    blocks, saved = [], []
    for period, day in enumerate(["2020-03-02", *p.FOLDS]):
        n = 400 if not period else 80
        signal = np.tile([-1.0, 1.0], n // 2)
        values = dict(date=day, s=np.arange(n), x_pressure=signal)
        scores = dict(date=day, s=values["s"], asof=day)
        for name in p.PLANS:
            values[name + "_entry_s"] = np.where(signal > 0, values["s"] + 6, np.nan)
            values[name + "_reason"] = np.where(signal > 0, "time", "skip")
            values[name + "_gross"] = 0.0
            scores["y_" + name] = np.where(signal > 0, -p.FEE, 0.0)
            scores["mean_" + name] = -p.FEE / 2
            scores["ev_" + name] = -(1 + signal) * p.FEE / 2
        blocks.append(pd.DataFrame(values))
        if period:
            saved.append(pd.DataFrame(scores))
    return pd.concat(blocks, ignore_index=True), pd.concat(saved, ignore_index=True)


@unittest.skipUnless(RESEARCH, "requires research extra")
class ParticipationTests(unittest.TestCase):
    def test_entry_predictable_but_gross_payoff_constant(self):
        events, saved = example()
        study = p.compare(events, saved)
        json.dumps(study, allow_nan=False)
        self.assertEqual(study["highest"]["counts"]["touch"], len(saved))
        for plan in study["plans"].values():
            self.assertEqual(plan["historical_brier"], 0.25)
            self.assertGreater(plan["brier_gain"]["simultaneous95"][0], 0)
            self.assertAlmostEqual(plan["ranking"]["rank_correlation"], -1)
            self.assertEqual(plan["ranking"]["fill"]["top_minus_bottom"]["value"], -1)
            self.assertIsNone(plan["ranking"]["gross_per_fill_usd"]["top"])
            parts = plan["mse_gain_usd2"]
            self.assertAlmostEqual(parts["gross"]["value"], 0)
            self.assertAlmostEqual(parts["gain"]["value"], p.FEE**2 / 4)

    def test_later_entry_changes_do_not_affect_same_fold(self):
        events, saved = example()
        x, entries = p.inputs(events), p._entries(events)
        net = p.outcomes(events).to_numpy()
        before = p.walk(x, entries, net, saved)[1]
        # Swap actual fills within the first evaluation day, keeping its rate.
        changed = entries.copy()
        changed.loc[x.date == p.FOLDS[0]] = 1 - changed.loc[x.date == p.FOLDS[0]]
        after = p.walk(x, changed, net, saved)[1]
        np.testing.assert_array_equal(before[:80], after[:80])
        self.assertFalse(np.array_equal(before[80:], after[80:]))
        with self.assertRaises(ValueError):
            p.walk(x, entries, net, saved.assign(asof="2023-07-01"))
        with self.assertRaises(ValueError):
            p.walk(x, entries, net, saved.assign(mean_break=0))
        with self.assertRaises(ValueError):
            p.walk(x.assign(date="2024-01-02"), entries, net, saved)

    def test_entry_status_includes_unresolved_and_excludes_cancels(self):
        events, _ = example()
        a = events.iloc[:2].copy()
        a["break_reason"] = ["cancel", "unresolved"]
        a["break_gross"] = [0.0, np.nan]
        np.testing.assert_array_equal(p._entries(a)["break"], [0, 1])
        with self.assertRaises(ValueError):
            p._entries(a.assign(break_entry_s=np.nan))

    def test_tied_scores_split_fractional_quartiles(self):
        rank, low, high = p._ranks([1, 1, 2, 2, 3, 3, 0, 0], ["a"] * 6 + ["b"] * 2)
        np.testing.assert_allclose(low, [0.75, 0.75, 0, 0, 0, 0, 0.25, 0.25])
        np.testing.assert_allclose(high, [0, 0, 0, 0, 0.75, 0.75, 0.25, 0.25])
        np.testing.assert_allclose(rank, [-1 / 3, -1 / 3, 0, 0, 1 / 3, 1 / 3, 0, 0])

    def test_error_decomposition_and_month_resampling(self):
        entry = np.array([0, 1, 1, 1], dtype=float)
        net = np.array([0, -10, 15, np.nan])
        d = np.array([2.0, -1, 3, 9])
        parts = p._components(d, 0.25, p.FEE + 4, entry, net)
        np.testing.assert_allclose(parts["gross"], [0, 28, 66, np.nan])
        np.testing.assert_allclose(parts["gain"], (net - 1) ** 2 - (net - 1 - d) ** 2)
        mean = p._resampler(pd.Series(["2021-01-01"] * 2 + ["2021-02-01"] * 2))
        z = p._interval(mean(net))
        self.assertAlmostEqual(z["value"], 5 / 3)
        self.assertEqual(z["ci95"], [-5, 15])
