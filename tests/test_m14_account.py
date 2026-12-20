import unittest

import numpy as np
import pandas as pd

from quant import m14_account as a
from tests.test_m13_account import offer


def panel(*items):
    frame = pd.DataFrame(items)
    return a.gate(
        frame.drop(columns=["best_side", "score", "edge_r"]).assign(
            signed_r=0.15, market_r=-0.12, clock_r=0.01
        )
    )


class AccountTest(unittest.TestCase):
    def test_strict_cost_and_sign(self):
        value = 3.72 / 40
        x = np.array([value, -value, 0, value + 1e-6, -value - 1e-6])
        best, side, _ = a.decision(x, np.full(5, 8))
        self.assertEqual(list(best), [1, -1, 1, 1, -1])
        self.assertEqual(list(side), [0, 0, 0, 1, -1])
        for bad in [np.nan, np.inf]:
            with self.assertRaises(ValueError):
                a.decision([bad], [8])
        with self.assertRaises(ValueError):
            a.decision([1], [8.1])

    def test_no_quota_distinct_control_scores(self):
        q = panel(*(offer(1000 + 600 * i, side=-1) for i in range(9)))
        self.assertTrue(a.route(q, "model", "normal").side.eq(1).all())
        self.assertEqual(len(a.route(q, "model", "normal")), 9)
        self.assertEqual(len(a.route(q, "clock", "normal")), 0)
        self.assertTrue(a.route(q, "market", "normal").side.eq(-1).all())
        self.assertTrue(a.route(q, "rule", "normal").side.eq(-1).all())
        self.assertTrue(a.route(q, "inverse", "normal").side.eq(1).all())
        self.assertTrue(q.v13_side.eq(-1).all())
        self.assertEqual(len(a.route(q, "model", "both")), 9)

    def test_intervening_decision_cannot_know_gap(self):
        q = panel(offer(100, reason="gap"), offer(500), offer(700))
        log = []
        a.route(q, "model", "normal", log=log)
        self.assertEqual([r["status"] for r in log], ["sent", "occupied", "halt"])
        q.loc[0, "n_long_reason"] = "time"
        other = []
        a.route(q, "model", "normal", log=other)
        self.assertEqual(log[:2], other[:2])
        self.assertEqual(other[-1]["status"], "sent")

    def test_decision_order_and_integrity(self):
        q = panel(offer(100), dict(offer(100), s=90))
        q.loc[1, "signed_r"] = 0.3
        self.assertEqual(a.route(q, "model", "normal").s.tolist(), [90])
        self.assertEqual(a.route(q, "market", "normal").s.tolist(), [80])
        self.assertEqual(a.route(q.iloc[::-1], "model", "normal").s.tolist(), [90])
        with self.assertRaises(ValueError):
            a.route(q.assign(v14_side=0), "model", "normal")
        with self.assertRaises(ValueError):
            a.route(pd.concat([q, q]), "model", "normal")

    def test_unresolved_never_implies_known_ending(self):
        q = panel(
            offer(100),
            offer(700, reason="cancel"),
            offer(1300, reason="unresolved"),
            offer(2000, date="2023-01-04", gross=30),
        )
        rows = a.route(q, "model", "normal")
        check = a.settled_prefix(rows)
        self.assertEqual(
            check,
            dict(
                first_missing="2023-01-03",
                trigger=1300,
                completed=1,
                net=1.28,
                ending=None,
                later_attempts=1,
            ),
        )
        self.assertEqual(a.settled_prefix(rows.iloc[:2])["ending"], 30001.28)
        self.assertEqual(a.settled_prefix(rows.iloc[:0])["ending"], 30000)
        with self.assertRaises(ValueError):
            a.settled_prefix(rows.iloc[::-1])

    def test_no_trades_still_reconcile(self):
        rows = a.route(panel(offer(100)), "clock", "normal")
        self.assertEqual(a.settled_prefix(rows)["ending"], 30000)
