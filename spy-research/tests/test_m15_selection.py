"""Small exact reassignments, causal routing and occupancy checks."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import pandas as pd

    from tools import m15_selection as study


@unittest.skipUnless(RESEARCH, "research dependencies")
class Selection(unittest.TestCase):
    def test_future_count_uses_earlier_price_even_with_fair_increments(self):
        fair = study.fair_walk()
        self.assertEqual(fair["-1"], dict(actual=0, placebo=-0.5, lift=0.5))
        self.assertEqual(fair["1"], dict(actual=0, placebo=0.5, lift=-0.5))

    def test_each_match_preserves_observed_count_and_its_own_cells(self):
        days = ["2025-03-03", "2025-04-01"]
        q = pd.DataFrame(
            [
                # Two approvals share a price and risk band, one varies in rule.
                (1, 1, 0, 1, 12),
                (1, -1, 0, 1, 8),
                (0, 1, 0, 1, -12),
                (0, 1, 1, -1, 24),
                (1, 1, 2, -1, None),  # no known outcome
            ],
            columns=["active", "rule", "stop_band", "side", "net"],
        )
        q["active"] = q.active.astype(bool)
        q["cash"] = False
        q["date"] = days[0]
        months = study.Months(days, q.date)

        def result(key):
            return study.matched(q, months, study.CELLS[key])

        self.assertAlmostEqual(result("reaction")["all"]["placebo"], (8 + 8) / 2)
        self.assertAlmostEqual(result("risk")["all"]["placebo"], 8 / 3)
        self.assertAlmostEqual(result("intersection")["all"]["placebo"], 4)
        self.assertEqual(result("intersection")["varied"]["n"], 1)
        self.assertEqual(result("intersection")["varied"]["lift"], 12)
        self.assertIsNone(result("intersection")["varied"]["lift_ci"])

    def test_routing_separates_zero_cancel_from_unknown_and_replacement(self):
        q = pd.DataFrame(
            [
                ("filled", 0, 4),
                ("occupied", 0, None),
                ("occupied", 0, -3),
                ("loss_budget", 1, 8),
                ("cancel", 0, 0),
                ("unresolved", 0, None),
                ("pass", 0, 100),
            ],
            columns=["status", "shadow", "net"],
        )
        q["shadow"] = q.shadow.astype(bool)
        q["active"] = q.status.ne("pass")
        q["date"] = "2026-11-02"
        m = study.Months([q.date[0]], q.date)
        r = study.routing(q, m)
        self.assertEqual(r["approved"]["count"], 6)
        self.assertEqual(r["approved"]["mean"], 9 / 4)
        self.assertEqual(r["occupied"]["contribution"], -7 / 4)
        self.assertEqual(r["unresolved"]["n"], 0)
        self.assertIsNone(r["unresolved"]["mean"])
        self.assertEqual(r["cancel"]["n"], 1)
        self.assertEqual(sum(r[k]["contribution"] for k in study.STATUS), 9 / 4 - 4)
        d = study.shadow_comparison(q)
        self.assertEqual(d["loss_budget"], dict(n=1, net=8))
        self.assertEqual(d["displaced"], dict(n=1, net=4))
        self.assertEqual(d["all"], dict(n=1, net=8))
        q.loc[0, "status"] = "pass"
        with self.assertRaisesRegex(ValueError, "Unclassified"):
            study.routing(q, m)
