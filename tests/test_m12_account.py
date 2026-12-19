import unittest

import numpy as np
import pandas as pd

from quant.m12_account import account_stats, marked, route
from tools.m12_build import screen


def observation(at, d=1, sign=1, later=0, **kwargs):
    r = dict(
        date="2025-03-04",
        s=at,
        trigger=at + later,
        d=d,
        stage=int(later > 0),
        pts=10.0,
        v12_side=sign,
        trade_side=sign,
        rule=sign,
    )
    for prefix, fee in [("n", 3.72), ("z", 6.22)]:
        r.update({prefix + "_entry": 5000, prefix + "_entry_s": r["trigger"] + 6})
        for side, k in [(1, "long"), (-1, "short")]:
            values = dict(
                exit_s=at + 600,
                exit=5001,
                reason="time",
                gross=5 * side,
                net=5 * side - fee,
                low=-15,
                high=15,
                intra_drawdown=15,
            )
            values.update(kwargs)
            r.update({prefix + "_" + k + "_" + name: v for name, v in values.items()})
    return r


class TestM12Account(unittest.TestCase):
    def test_future_quality_cannot_change_contact(self):
        frame = pd.DataFrame(
            [
                observation(100),
                observation(100, later=60),
                observation(500),
                observation(500, later=30),
            ]
        )
        q = pd.DataFrame({"ok": [True, False, False, True], "quality": ["a", "b", "b", "a"]})
        self.assertEqual(screen(frame, q).trigger.tolist(), [100])
        self.assertEqual(screen(frame.iloc[:1], q.iloc[:1]).trigger.tolist(), [100])

    def test_recheck_at_release(self):
        frame = pd.DataFrame(
            [
                observation(940, later=60),
                observation(400),
                observation(999),
                observation(1000),
                observation(1600),
            ]
        )
        r = route(frame, "v12", "normal")
        self.assertEqual(r.s.tolist(), [400, 940, 1600])
        self.assertEqual(r.trigger.tolist(), [400, 1000, 1600])
        self.assertEqual(r.side.tolist(), [1, 1, 1])
        self.assertEqual(route(frame, "v11", "normal").s.tolist(), [400, 1000, 1600])

    def test_busy_wait_and_tie(self):
        frame = pd.DataFrame(
            [
                observation(1, sign=0),
                observation(1, later=60),
                observation(2),
                observation(700, d=1),
                observation(700, d=-1),
            ]
        )
        r = route(frame, "v12", "normal")
        self.assertEqual(r.s.tolist(), [2, 700])
        self.assertEqual(r.d.tolist(), [1, -1])

    def test_no_quota_and_no_reset(self):
        frame = pd.DataFrame([observation(t) for t in range(0, 6000, 600)])
        self.assertEqual(len(route(frame, "v12", "both")), 10)
        bad = observation(1, net=-9983.72, gross=-9980)
        day2 = observation(3)
        day2["date"] = "2026-01-02"
        self.assertEqual(len(route(pd.DataFrame([bad, day2]), "v12", "normal")), 1)

    def test_daily_risk(self):
        prior = observation(1, net=-248.72, gross=-245)
        r = route(pd.DataFrame([prior, observation(900)]), "v12", "normal")
        self.assertEqual(len(r), 1)
        self.assertEqual(r.risk.iloc[0], 53.72)

    def test_interrupted(self):
        for reason, n in [("cancel", 2), ("gap", 1), ("unresolved", 1)]:
            params = {"cancel": (0, 0), "gap": (5, 1.28), "unresolved": (np.nan, np.nan)}
            gross, net = params[reason]
            frame = pd.DataFrame(
                [observation(1, reason=reason, gross=gross, net=net), observation(601)]
            )
            r = route(frame, "v12", "normal")
            self.assertEqual(len(r), n)
            self.assertEqual(r.cost.iloc[0], 3.72 if reason == "gap" else 0)
            stats = account_stats(r, ["2025-03-04"])
            self.assertEqual(stats["unresolved"], int(reason == "unresolved"))

    def test_marked_drawdown(self):
        # 20 high, then down 15 to first close. Second path loses another 15 and a fee.
        rows = pd.DataFrame(
            [
                dict(reason="time", net=1.28, cost=3.72, high=20, low=0, intra_drawdown=15),
                dict(reason="stop", net=-18.72, cost=3.72, high=1, low=-15, intra_drawdown=16),
            ]
        )
        self.assertEqual(marked(rows), 33.72)
        rows.loc[1, ["high", "intra_drawdown"]] = [50, 65]
        self.assertEqual(marked(rows), 65.0)

    def test_stay_flat(self):
        book = route(pd.DataFrame([observation(1, sign=0)]), "v12", "normal")
        a = account_stats(book, ["2025-03-04"])
        self.assertEqual(a["net"], 0)
        self.assertEqual(a["ci"], [0, 0])
        self.assertEqual(a["marked_drawdown"], 0)
        self.assertIsNone(a["hit"])

    def test_reject_duplicate_proposals(self):
        with self.assertRaises(ValueError):
            route(pd.DataFrame([observation(20), observation(20, later=60)]), "v12", "normal")
