"""Check raw reaction returns, cost gating, abstentions and matched approvals."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tests.test_m13_challenge import offer
    from tools import m14_reaction_check as m


@unittest.skipUnless(RESEARCH, "research dependencies")
class ReactionCheck(unittest.TestCase):
    def setUp(self):
        self.days = ["2025-01-02", "2026-08-03"]
        self.a = pd.DataFrame(
            [
                offer(1, -20, 10, rule=-1),
                offer(2, -30, 30, rule=-1),
                offer(3, 100, -40),
                offer(1, -20, np.nan, date=self.days[1]),
                offer(2, np.nan, 20, date=self.days[1]),
            ]
        )
        self.scores = self.a[m.ID].assign(reaction_r=[0.25, 0, -1, 0.2, 0.2], side=[-1, 0, 0, 1, 1])

    def test_always_follow_baseline_and_rule_specific_approval_placebo(self):
        result = m.check(self.a, self.scores.iloc[::-1], self.days)
        json.dumps(result, allow_nan=False)
        normal = result["normal"]["all"]
        self.assertEqual(normal["all"]["forecast"]["n"], 4)
        self.assertAlmostEqual(normal["all"]["forecast"]["realized"], 30 - 3.72)
        active = normal["active"]
        self.assertEqual((active["n"], active["unresolved"]), (3, 1))
        self.assertAlmostEqual(active["forecast"]["realized"], -5 - 3.72)
        self.assertAlmostEqual(active["signed_mse"]["model"], 0.7**2 / 2)
        self.assertAlmostEqual(normal["selection"]["all"]["lift"], -5)
        self.assertAlmostEqual(normal["selection"]["varied"]["lift"], -10)
        stress = result["both"]["all"]["active"]["forecast"]
        self.assertAlmostEqual(stress["realized"], -5 - 6.22)
        self.assertEqual(stress["predicted"], active["forecast"]["predicted"])

    def test_canceled_reactions_and_zero_approvals(self):
        a = self.a.copy()
        a.loc[0, ["n_short_net", "n_short_gross", "n_short_reason"]] = [0, 0, "cancel"]
        scores = self.scores.assign(reaction_r=3.72 / 40, side=0)
        result = m.check(a, scores, self.days)["normal"]["all"]
        self.assertEqual(result["all"]["canceled"], 1)
        self.assertAlmostEqual(result["all"]["forecast"]["realized"], (110 - 3 * 3.72) / 4)
        self.assertEqual(result["active"]["n"], 0)
        self.assertIsNone(result["selection"]["all"]["lift"])
        self.assertIsNone(result["active"]["forecast"]["realized_ci"])

    def test_reject_wrong_side_key_and_cost(self):
        for bad in (self.scores.assign(side=1), self.scores.iloc[:-1]):
            with self.assertRaisesRegex(ValueError, "decision"):
                m.check(self.a, bad, self.days)
        with self.assertRaisesRegex(ValueError, "costs"):
            m.check(self.a.assign(n_short_net=10), self.scores, self.days)
