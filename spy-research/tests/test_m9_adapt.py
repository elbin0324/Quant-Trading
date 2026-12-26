"""Known answers for the paired annual learner at either decision clock."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m9_adapt as m


def panel():
    # One session per month with a different number of overlapping opportunities.
    dates = pd.Series(pd.date_range("2021-01-01", periods=24, freq="MS").strftime("%Y-%m-%d"))
    dates = dates.repeat(np.arange(1, 25)).reset_index(drop=True)
    x = pd.DataFrame({"constant": np.ones(len(dates))})
    common = np.arange(len(dates)) - 120.0
    y = pd.DataFrame(dict(hold=common, lock=common + 20, close=common - 10, trail=common))
    return x, y, dates


@unittest.skipUnless(RESEARCH, "research dependencies")
class AdaptiveActions(unittest.TestCase):
    def test_hold_prior_and_equal_session_weight_for_paired_gains(self):
        x, y, dates = panel()
        q = m.fit_predict(x, y, dates)
        first = dates < "2022"
        scores = q.filter(like="score_")
        self.assertTrue((scores[first] == 0).all().all())
        self.assertTrue((q.choice[first] == "hold").all())
        self.assertTrue((q.train_n[first] == 0).all())
        self.assertTrue((q.train_n[~first] == first.sum()).all())
        self.assertTrue((q.choice[~first] == "lock").all())
        self.assertTrue((q.score_hold == 0).all())
        # Ridge sees 12 day units. Each tree has six months to estimate its one leaf.
        shrink = (12 / (12 + 30) + 6 / (6 + 10)) / 2
        np.testing.assert_allclose(q.score_lock[~first], 20 * shrink)
        np.testing.assert_allclose(q.score_close[~first], -10 * shrink)
        np.testing.assert_allclose(q.score_trail, 0)

    def test_heterogeneous_decisions_and_independent_calls(self):
        dates = pd.Series(pd.date_range("2021-01-01", periods=14, freq="MS").strftime("%Y-%m-%d"))
        dates = dates.repeat(40).reset_index(drop=True)
        x = pd.DataFrame({"trend": np.tile([-1.0, 1.0], len(dates) // 2)})
        benefit = 30 * x.trend
        y = pd.DataFrame(dict(hold=0.0, lock=benefit, close=-benefit, trail=-1.0))
        q = m.fit_predict(x, y, dates)
        live = dates >= "2022"
        expected = np.where(x.trend[live] > 0, "lock", "close")
        np.testing.assert_array_equal(q.choice[live], expected)
        other = m.fit_predict(x, y.rename(columns={"lock": "trail", "trail": "lock"}), dates)
        self.assertTrue((other.choice[live & (x.trend > 0)] == "trail").all())
        pd.testing.assert_frame_equal(q, m.fit_predict(x, y, dates), check_exact=True)

    def test_prediction_year_and_appended_stress_never_affect_training(self):
        x, y, dates = panel()
        x["vary"] = np.sin(np.arange(len(x)))
        y.loc[0, "trail"] = np.nan
        q = m.fit_predict(x, y, dates)
        self.assertEqual(q.train_n.iloc[-1], (dates < "2022").sum() - 1)
        y.loc[0, "lock"] = -1e9  # One unknown action excludes all its alternatives.
        y.loc[dates >= "2022", "close"] = 1e9
        pd.testing.assert_frame_equal(q, m.fit_predict(x, y, dates), check_exact=True)
        shock = x.copy()
        shock.loc[dates < "2022", "vary"] = 1e8
        # Duplicate indices and out-of-order years result from concatenating scenarios.
        both = m.fit_predict(
            pd.concat([x, shock]),
            pd.concat([y, y * np.nan]),
            pd.concat([dates, dates]),
        )
        for output in (both.iloc[: len(x)], both.iloc[len(x) :]):
            pd.testing.assert_frame_equal(q, output, check_exact=True)

    def test_fewer_than_six_complete_months_waits(self):
        x, y, dates = panel()
        y.loc[(dates >= "2021-06") & (dates < "2022"), "close"] = np.nan
        q = m.fit_predict(x, y, dates)
        self.assertEqual(q.train_n.iloc[-1], 15)
        self.assertTrue((q.choice == "hold").all())
        self.assertFalse(q.filter(like="score_").to_numpy().any())

    def test_honest_leaf_uses_only_estimation_labels_and_keeps_extreme_losses(self):
        x = np.repeat([-1.0, 1.0, -1.0], [40, 40, 2]).reshape(-1, 1)
        grow = np.arange(len(x)) < 80
        y = np.repeat(x * 50, 3, axis=1)
        y[-2:] = [[-700, 80, 50], [30, 20, -50]]
        w = np.ones(len(x))
        w[-1] = 0.5
        observed = m._tree(x, y, w, grow, 1, np.array([[-1.0], [1.0]]))
        np.testing.assert_allclose(observed[0], (y[-2] + 0.5 * y[-1]) / 11.5)
        np.testing.assert_array_equal(observed[1], 0)

    def test_every_tree_splits_on_whole_months(self):
        ids = np.repeat(np.arange(11), np.arange(1, 12))
        x = np.zeros((len(ids), 2))
        y = np.zeros((len(ids), 3))

        def check(x, y, weights, grow, seed, test):
            self.assertEqual(len(set(ids[grow])), 5)
            self.assertFalse(set(ids[grow]) & set(ids[~grow]))
            return np.ones((len(test), 3))

        with patch.object(m, "_tree", side_effect=check) as tree:
            scores = m._forest(x, y, np.ones(len(x)), ids, x[:5])
        self.assertEqual(tree.call_count, 96)
        np.testing.assert_array_equal(scores, 1)

    def test_one_tick_agreement_and_ties(self):
        linear = np.array([[1.25, 1, 20], [1, 0, 2], [4, 3, 0]])
        forest = np.array([[1.25, 1, -1], [-1, 50, 1], [2, 3, 0]])
        score, chosen = m._choose(linear, forest)
        np.testing.assert_allclose(score, (linear + forest) / 2)
        np.testing.assert_array_equal(chosen, ["hold", "trail", "lock"])

    def test_invalid_schema_dates_and_values(self):
        x, y, dates = panel()
        for args in (
            (x, y.iloc[::-1], dates),
            (x, y, dates.iloc[::-1]),
            (x.assign(bad=np.nan), y, dates),
            (x, y.assign(hold=np.inf), dates),
            (x, y.drop(columns="trail"), dates),
            (x, y.assign(extra=0), dates),
            (x, y, dates.mask(dates.index == 0)),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(*args)
