"""Check forecast-only entry screens, no participation constraints, and empty accounts."""

from importlib.util import find_spec
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "duckdb"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_open as study

DAY = "2025-01-02"


@skipUnless(RESEARCH, "research and archive dependencies")
class OpenStudy(TestCase):
    def setUp(self):
        q = pd.DataFrame(
            dict(
                date=DAY,
                s=0,
                trigger=0,
                plan=["sweep", "break", "reject", "retest"],
                family=["rejection", "break", "rejection", "retest"],
                side=1,
                atr=1,
                trigger_mark=5000,
                lo=4999.5,
                hi=5000.5,
                z_pts=6,
                struct_pts=4,
                joint=[4, 4, 4.5, 3.72],
                rule=[4.1, 0, -15, 3.72],
                joint_limit=100,
                rule_limit=100,
                ev_simple=200,
            )
        )
        for method in study.EXITS:
            q["ev_" + method] = -10.0
        q["ev_scalp"] = [6, 3, 5, 3.72]
        q["ev_runner"] = [2, 3, 3, 3.72]
        q["ev_trail"] = [1, 7, 2, 2]
        self.q = q

    def test_scores_exclude_simple_and_ignore_limits(self):
        values = study.scores(self.q)
        self.assertEqual(values.staged.tolist(), [4, 3, 4, 3.72])
        self.assertEqual(values.optimistic.tolist(), [6, 7, 5, 3.72])
        expected = {"staged": [2, 0], "optimistic": [1, 0, 2], "joint": [2, 1, 0], "rule": [0]}
        for name in study.SCREENS:
            self.assertEqual(study.orders(self.q, values[name]).index.tolist(), expected[name])
        with self.assertRaises(ValueError):
            study.scores(self.q.assign(ev_trail=np.nan))
        with self.assertRaises(ValueError):
            study.orders(self.q, values.rule.iloc[::-1])

    def test_empty_period_keeps_calendar_and_no_uncertainty_claim(self):
        empty = self.q.iloc[0:0]
        orders = study.orders(empty, empty.rule)
        prices = study.price(empty, empty, Path("."))
        dates = [DAY, "2025-01-03"]
        v = study.run_screen(orders, prices, "normal", dates)
        for item in v.values():
            self.assertEqual((item["n"], item["counts"], item["ending"]), (0, [2], 30000))
            self.assertEqual(item["net"], 0)
            self.assertIsNone(item["ci"])
            self.assertIsNone(item["vs_runners"]["paired_ci"])

    def test_same_prices_for_all_screens_and_stress_costs(self):
        q = self.q.iloc[:1]
        t = np.arange(0, 36, 3)
        p = 5000 + np.array([0, 0, 0, 3, 4, 1, 0.75, -1, -5, -6, -7, -8])
        with patch.object(study.partial.risk, "read", return_value=np.column_stack((t, p))):
            prices = study.price(q, q, Path("."))
        orders = study.orders(q, study.scores(q).staged)
        v = study.run_screen(orders, prices, "normal", [DAY])
        self.assertEqual(v["split"]["net"], -17.44)
        self.assertEqual(v["tighten"]["vs_split"]["fixed_change"], 25)
        slow = study.run_screen(orders, prices, "both", [DAY])
        self.assertEqual(slow["split"]["cost"], 12.44)
        self.assertEqual(slow["split"]["partial"], 0)
        archive = {}
        for key, method in (("runners", "runner"), ("targets", "scalp")):
            single = prices["normal", key].copy()
            single["gross"] /= 2
            archive[method] = single
        study.audit(prices, archive, q, "normal")
        archive["runner"].loc[0, "gross"] += 1
        with self.assertRaises(ValueError):
            study.audit(prices, archive, q, "normal")
