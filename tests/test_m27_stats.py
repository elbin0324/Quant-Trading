"""Synthetic account panels. No model fitting or historical prices."""

import json
import unittest
from itertools import product
from unittest.mock import patch

from tests.test_m21_stats import DAYS, HAS_RESEARCH

if HAS_RESEARCH:
    import pandas as pd

    from quant import m27_stats as audit


def records(*, abstain=False):
    daily, ledger = [], []
    for name, funding, lag in product(audit.POLICIES, audit.FUNDING, audit.DELAYS):
        book = dict(policy=name, funding=funding, delay=lag)
        loss = 0
        # All filled orders break even before friction. The joint book skips two losses.
        for i, day in enumerate(DAYS):
            if funding == "reset":
                loss = 0
            n = int(i > 0 and not abstain and (name != "joint" or i <= 2))
            cost = n * audit.COST[lag]
            loss += cost
            amounts = dict(gross_cents=0, cost_cents=cost, net_cents=-cost)
            daily.append(
                dict(
                    **book,
                    date=day,
                    **amounts,
                    n=n,
                    contracts=n,
                    balance_cents=audit.START - loss,
                    marked_drawdown_cents=loss,
                    floor_blocks=0,
                    over_reserve=0,
                )
            )
            if i:
                ledger.append(
                    dict(
                        **book,
                        date=day,
                        s=1600,
                        d=1,
                        r=12,
                        phase="sweep",
                        status="sent" if n else "wait",
                        side=n,
                        qty=n,
                        mode="trail" if n else None,
                        review_s=None,
                        **amounts,
                        risk_cents=1500 * n + cost,
                        max_adverse_cents=cost,
                        max_favorable_cents=0,
                        drawdown_cents=cost,
                    )
                )
    return [pd.DataFrame(rows).sample(frac=1, random_state=13) for rows in (daily, ledger)]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class AccountEvidence(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_improving_on_local_alone_is_not_a_profit(self):
        r = audit.stats(*records(), days=DAYS)
        json.dumps(r, allow_nan=False)
        self.assertEqual((r["seed"], r["dates"], r["clocks"]), (27027, 5, 4))
        self.assertFalse(r["primary"]["all_positive_lower"])
        pairs = r["primary"]["comparisons"]
        self.assertEqual(sum(map(len, pairs.values())), 8)
        for funding in audit.FUNDING:
            for delay, cents in audit.COST.items():
                label, spent = str(delay), 2 * cents / 100
                b = r["books"]["joint"][funding][label]
                self.assertEqual((b["n"], b["active"], b["mean_entries"]), (2, 2, 0.4))
                self.assertFalse(b["cadence"])
                self.assertEqual(b["cost"], spent)
                self.assertLess(b["mean_utility"], b["daily"])
                self.assertEqual(pairs[funding + "_vs_cash"][label]["net"], -spent)
                self.assertEqual(pairs[funding + "_vs_local"][label]["net"], spent)
                self.assertAlmostEqual(pairs[funding + "_vs_local"][label]["daily"], spent / 5)
                delta = r["incremental"][funding][label]
                self.assertEqual(delta["gross"], 0)
                self.assertEqual(delta["cost"], -spent)
                self.assertEqual(delta["right_only"]["by_status"]["wait"]["net"], spent)
                self.assertEqual(r["capital"]["joint"][label]["net"], 0)

    def test_restart_resets_risk_and_cash(self):
        joint = audit.stats(*records())["books"]["joint"]
        self.assertEqual(joint["continuous"]["6"]["marked_drawdown"], 7.44)
        self.assertEqual(joint["continuous"]["6"]["ending"], 29992.56)
        self.assertEqual(joint["reset"]["6"]["marked_drawdown"], 3.72)
        self.assertIsNone(joint["reset"]["6"]["ending"])

    def test_marked_loss_can_recover_before_settlement(self):
        d, a = records()
        use = a.policy.eq("joint") & a.funding.eq("reset") & a.date.eq(DAYS[1])
        a.loc[use, ["max_adverse_cents", "drawdown_cents"]] = 31000
        day = d.policy.eq("joint") & d.funding.eq("reset") & d.date.eq(DAYS[1])
        d.loc[day, "marked_drawdown_cents"] = 31000
        result = audit.stats(d, a)["books"]["joint"]["reset"]["6"]
        self.assertEqual(result["marked_over_reserve"], 1)
        self.assertEqual(result["marked_days_over_budget"], 1)
        self.assertEqual(result["marked_days_below_floor"], 0)
        self.assertEqual(result["over_reserve"], 0)
        self.assertEqual(result["days_over_budget"], 0)

    def test_abstention_cannot_pass(self):
        r = audit.stats(*records(abstain=True))
        self.assertFalse(r["primary"]["all_positive_lower"])
        self.assertIsNone(
            r["primary"]["comparisons"]["continuous_vs_cash"]["6"]["simultaneous_lower"]
        )

    def test_disjoint_decision_changes(self):
        def panel(side, qty, mode, gross, missing):
            a = pd.DataFrame(dict(side=side, qty=qty, mode=mode, gross_cents=gross))
            a["cost_cents"] = 372 * a.qty
            a["status"] = "sent"
            a.loc[a.qty.eq(0), "status"] = missing
            return a

        a = panel(
            [1, 1, 1, 1, 1, 0], [1, 1, 2, 1, 1, 0], ["trail"] * 6, [0] + [500] * 4 + [0], "floor"
        )
        b = panel(
            [1, 1, 1, -1, 0, 1],
            [1, 1, 1, 2, 0, 1],
            ["trail"] + ["flat"] * 5,
            [0] * 5 + [500],
            "occupied",
        )
        r = audit._bridge(a, b)
        groups = ["same", "review", "size", "side", "left_only", "right_only"]
        self.assertEqual([r[k]["n"] for k in groups], [1] * 6)
        self.assertEqual(r["left_only"]["by_status"]["occupied"]["net"], 1.28)
        self.assertEqual(r["right_only"]["by_status"]["floor"]["net"], -1.28)
        self.assertEqual(r["review"]["net"], 5)
        self.assertAlmostEqual(sum(r[k]["net"] for k in groups), r["net"])
        b.loc[0, "gross_cents"] = 125
        with self.assertRaises(ValueError):
            audit._bridge(a, b)

    def test_reject_dropped_calendar_orders_and_inconsistent_risk(self):
        d, a = records()
        for daily, ledger in [
            (d[d.date.ne(DAYS[0])], a),
            (d.iloc[1:], a),
            (d, a.iloc[1:]),
            (d, pd.concat([a, a.tail(1)])),
            (d.assign(marked_drawdown_cents=0), a),
            (d.assign(balance_cents=audit.START), a),
            (d, a.assign(cost_cents=0)),
            (d, a.assign(net_cents=float("nan"))),
            (d, a.assign(max_favorable_cents=125)),
            (d, a.assign(gross_cents=0.1)),
        ]:
            with self.assertRaises(ValueError):
                audit.stats(daily, ledger, days=DAYS)
