"""A single frozen forecast cutoff without current-year or settlement inputs."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m17_pace import evaluate, offers

DAYS = ["2021-01-06", "2022-01-04", "2022-01-05", "2025-03-04"]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Pace(unittest.TestCase):
    @staticmethod
    def slots(day, scores, signs=None):
        signs = signs or [1] * len(scores)
        return pd.DataFrame(
            [
                dict(
                    date=day,
                    s=59400 + i * 1800,
                    cash=1,
                    breadth_common=value - abs(d),
                    breadth_direction=d,
                    breadth_side=d if value > 3.72 + 1e-12 else 0,
                )
                for i, (value, d) in enumerate(zip(scores, signs, strict=True))
            ]
        )

    def test_linear_quantile_includes_passes_excludes_future_and_non_cash(self):
        prior = self.slots(DAYS[0], [-3, 2])
        night = prior.iloc[:1].assign(s=5400, cash=0, breadth_common=1e6, breadth_side=0)
        new = self.slots(DAYS[1], [1.5, 1.25, 1.5, 10], [-1, 1, 0, 1])
        later = self.slots(DAYS[3], [250])
        x = pd.concat([night, prior, new, later], ignore_index=True)
        orders, cutoffs = offers(x)
        self.assertEqual(cutoffs["2022"], dict(n_prior=2, cutoff=1.5, cash=4, ties=2))
        self.assertEqual(cutoffs["2025"]["n_prior"], 6)
        self.assertEqual(orders.pace.to_list(), [-1, 0, 0, 1, 1])
        self.assertEqual(orders.breadth.to_list(), [0, 0, 0, 1, 1])
        reduced, earlier = offers(x.loc[x.date < DAYS[3]].assign(net=-999))
        self.assertEqual(earlier["2022"], cutoffs["2022"])
        pd.testing.assert_frame_equal(orders.iloc[:-1], reduced)

    def test_high_threshold_preserves_existing_approvals_no_quota(self):
        x = pd.concat([self.slots(DAYS[0], [10]), self.slots(DAYS[1], [4] * 11)], ignore_index=True)
        q, c = offers(x)
        self.assertEqual(c["2022"]["cutoff"], 10)
        self.assertTrue(q.pace.eq(1).all())
        self.assertTrue(q.pace.eq(q.breadth).all())

    def test_no_training_duplicate_or_wrong_base(self):
        x = self.slots(DAYS[1], [2, 5])
        for bad in (x, pd.concat([x, x]), x.assign(date="2020-01-02"), x.assign(breadth_side=1)):
            with self.assertRaises(ValueError):
                offers(bad)

    def test_independent_funding_and_displaced_original(self):
        x = pd.concat([self.slots(DAYS[0], [1]), self.slots(DAYS[1], [2, 5])], ignore_index=True)
        x = x.assign(pts=10.0, mark=5000.0, es_return=1.0)
        for p, delay in (("n", 6), ("z", 12)):
            x[p + "_entry_s"] = x.s + delay
            x[p + "_entry"] = 5000.0
            for side in ("long", "short"):
                prefix = p + "_" + side + "_"
                x[prefix + "trigger"] = np.nan
                x[prefix + "exit_s"] = x.s + 1790
                x[prefix + "exit"] = [5000.0, 4996.0, 5002.0]
                x[prefix + "reason"] = ["time", "gap", "time"]
        report, ledger = evaluate(x, DAYS)
        self.assertEqual(report["days"], DAYS[1:])
        self.assertFalse(ledger.date.eq(DAYS[0]).any())
        for mode, fee in (("normal", 3.72), ("stress", 6.22)):
            a = report["accounts"]["pace"][mode]
            b = report["accounts"]["breadth"][mode]
            self.assertEqual((a["sessions"], a["approval_count"], a["n"]), (3, 2, 1))
            self.assertEqual(a["added"]["below_cost"], 1)
            self.assertEqual(a["routing"], dict(sent=1, halt=1))
            self.assertAlmostEqual(a["ending"], 30000 - 20 - fee)
            self.assertAlmostEqual(b["ending"], 30000 + 10 - fee)
            self.assertEqual(a["recent"]["n"], 0)
            comparison = report["differences"][mode]["all"]
            self.assertEqual(comparison["displaced"]["n"], 1)
            self.assertEqual(comparison["net"], -30.0)
            self.assertEqual(comparison["per_day"], -10.0)
            self.assertTrue(ledger.loc[ledger.added, "forecast"].eq(2).all())
