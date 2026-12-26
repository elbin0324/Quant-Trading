import unittest

import numpy as np
import pandas as pd

from quant import m14_account as a
from tests.test_m14_account import offer, panel
from tools.m14_report import GROUPS, effects, policy_block


class ReportTest(unittest.TestCase):
    def test_group_sums_and_invalid_partition(self):
        terms = [n for _, group in GROUPS for n in group]
        coef = np.arange(1, len(terms) + 1) * 0.001
        features = {c: 1.0 for c in terms}
        rows = pd.DataFrame([dict(date="2021-04-01", pts=8, signed_r=coef.sum(), **features)])
        fit = {"2021": dict(coef=coef.tolist(), features=terms)}
        x = effects(rows, fit)
        self.assertEqual(x.shape, (1, 6))
        self.assertAlmostEqual(x.sum(), 40 * coef.sum())
        with self.assertRaises(AssertionError):
            effects(rows.assign(signed_r=-0.15), fit)
        fit["2021"]["features"] = terms[1:]
        with self.assertRaises(ValueError):
            effects(rows, fit)

    def test_context_is_decoded_and_opposite_is_priced_independently(self):
        q = panel(offer(100)).assign(
            kind="break",
            level=4500,
            band=0.5,
            visit_s=92,
            x_level_count=1,
            x_volume_ok=True,
            x_volume_surge=2,
            x_history_tests=np.log1p(3),
        )
        events = {tuple(getattr(e, k) for k in a.ID): e for e in q.itertuples()}
        date = q.date.iloc[0]
        book = a.route(q, "model", "normal")
        args = (
            [date],
            {"ending": 30001.28, "n": 1, "attempts": 1},
            events,
            {date: [0] * 4},
            np.zeros((1, 6)),
            "signed_r",
        )
        b = policy_block(book, *args)
        trade = b["series"][0][7][0]
        self.assertEqual(trade[12], 4)
        self.assertEqual(trade[17], 3)
        self.assertEqual(trade[18], 8)
        self.assertEqual(trade[20], -872)
        with self.assertRaises(ValueError):
            policy_block(book.assign(entry_s=200), *args)
