"""Orientation, clipping and matched fills for the Model 8 direction audit."""

import unittest

import numpy as np
import pandas as pd

from tools.m8_direction import contributions, join_fills, support


class DirectionAudit(unittest.TestCase):
    def test_opposing_side_changes_orientation_after_centering(self):
        spec = dict(
            fields=["move"], mean=[1.0], scale=[2.0], center=[0.5], coef=[0.1], intercept=0.2
        )
        x = pd.DataFrame({"move": [101, 101, -99]})
        terms = contributions(spec, x, np.array([-1, 1, -1]))
        np.testing.assert_allclose(terms["move"], [0.35, -0.35, -0.45])
        np.testing.assert_allclose(terms.sum(axis=1), [0.55, -0.55, -0.25])

    def test_symmetric_gross_and_one_fee_on_matched_side(self):
        key = dict(date="2025-01-02", s=1, trigger=60, plan="reject")
        offer = dict(key, cue=-1, reaction=5.0, q_reaction=0.55, reaction_limit=1.0)
        a = pd.DataFrame([offer, dict(offer, s=2, trigger=90, reaction_limit=1.28)])
        trade = dict(
            key,
            forecast=5.0,
            q=0.55,
            side=1,
            score=5 - 3.72,
            threshold=1.0,
            gross=-10.0,
            net=-13.72,
            cost=3.72,
        )
        r = join_fills(a, pd.DataFrame([trade]))
        self.assertEqual(r.passed.tolist(), [True, False])
        self.assertEqual(r.cue_net.iloc[0], 6.28)
        self.assertEqual(support(r[r.filled]), dict(n=1, opposed=1))
        with self.assertRaises(ValueError):
            join_fills(a, pd.DataFrame([dict(trade, side=-1)]))
