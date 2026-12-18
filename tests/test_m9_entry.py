"""Causal timing and paired cost checks for the Model 9 entry screen."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m9_entry as m


def panel():
    days = pd.Series(pd.date_range("2021-01-01", periods=24, freq="MS").strftime("%Y-%m-%d"))
    days = days.repeat(np.arange(1, 25)).reset_index(drop=True)
    days.index = np.arange(len(days)) * 3 + 17
    x = pd.DataFrame({"level": 1.0}, index=days.index)
    return x, pd.Series(30.0, index=days.index), days


@unittest.skipUnless(RESEARCH, "research dependencies")
class Entry(unittest.TestCase):
    def test_pair_units_first_year_and_session_weighted_constant_forecast(self):
        x, y, days = panel()
        q = m.entry(x, y, days)
        first = days < "2022"
        self.assertTrue(q.index.equals(days.index))
        self.assertFalse(q.loc[first].to_numpy().any())
        self.assertTrue(q.train_n[~first].eq(first.sum()).all())
        # Twelve session units for the intercept, six for each tree's leaf mean.
        expected = 30 * (12 / (12 + 30) + 6 / (6 + 10)) / 2
        np.testing.assert_allclose(q.gross[~first], expected)
        self.assertTrue(q.trade[~first].all())
        self.assertFalse(m.entry(x, y / 2, days).trade.any())

    def test_strict_pair_threshold_without_agreement_requirement(self):
        x, y, days = panel()
        n = (days >= "2022").sum()
        ridge = np.full((n, 1), -1.0)
        forest = np.resize([15.88, 15.90, 15.86], (n, 1))
        with (
            patch.object(m, "_ridge", return_value=ridge),
            patch.object(m, "_forest", return_value=forest),
        ):
            q = m.entry(x, y, days)
        self.assertEqual(m.PAIR_COST, 7.44)
        self.assertEqual(q.trade[days >= "2022"].iloc[:3].tolist(), [False, True, False])

    def test_current_labels_and_appended_missing_rows_cannot_train(self):
        x, y, days = panel()
        x["vary"] = np.sin(np.arange(len(x)))
        first = days < "2022"
        y.iloc[0] = np.nan
        q = m.entry(x, y, days)
        self.assertEqual(q.train_n.iloc[-1], first.sum() - 1)
        y.loc[~first] = -1e9
        other = x.copy()
        other.loc[first, "vary"] = 1e6
        mixed = m.entry(pd.concat([x, other]), pd.concat([y, y * np.nan]), pd.concat([days, days]))
        pd.testing.assert_frame_equal(q, mixed.iloc[: len(x)], check_exact=True)
        pd.testing.assert_frame_equal(q, mixed.iloc[len(x) :], check_exact=True)

    def test_minimum_history_counts_prior_complete_months(self):
        x, y, days = panel()
        y.loc[(days >= "2021-06") & (days < "2022")] = np.nan
        q = m.entry(x, y, days)
        self.assertEqual(q.train_n.iloc[-1], 15)
        self.assertFalse(q.trade.any())
        self.assertFalse(q.gross.any())

    def test_reject_misaligned_or_invalid_training_data(self):
        x, y, days = panel()
        for args in (
            (x, y.iloc[::-1], days),
            (x, y, days.iloc[::-1]),
            (x, y.to_frame(), days),
            (x.assign(bad=np.nan), y, days),
            (x, y * np.inf, days),
            (x, y, days.mask(days.index == 17)),
        ):
            with self.assertRaises(ValueError):
                m.entry(*args)
