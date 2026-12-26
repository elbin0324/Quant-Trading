"""Accounting identities for paired active and passive MES entries."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if HAS_RESEARCH:
    import pandas as pd

    from quant.m18_attribution import evaluate


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class FillAccounting(unittest.TestCase):
    @staticmethod
    def frame():
        rows = []
        for i, (side, price, fill) in enumerate(
            [
                (1, 98, "must"),
                (-1, 100, "must"),
                (1, 102, "may"),
                (-1, 103, "may"),
                (-1, 96, "none"),
            ]
        ):
            level = 100 - side
            rows.append(
                dict(
                    date="2024-01-02",
                    s=59400 + 1800 * i,
                    status="ok",
                    side=side,
                    open=100.0,
                    real_limit=level,
                    level=level,
                    exit=price,
                    real_now=fill,
                    real_delay="may" if i == 0 else fill,
                    market_gross=5 * side * (price - 100),
                    real_gross=5 * side * (price - level),
                )
            )
        return pd.DataFrame(rows)

    def test_one_queue_choice_per_component(self):
        result = evaluate(self.frame())["results"]["now"]["primary"]
        self.assertEqual(result["must"]["passive_net"], -4.94)
        self.assertEqual(result["all"]["passive_net"], -4.88)
        for name, net, miss, delta in (
            ("lower", -17.41, -22.56, -3.81),
            ("upper", 7.59, 2.44, 21.19),
        ):
            row = result[name]
            self.assertEqual(row["fills"], 3)
            self.assertEqual(row["market_net"], -13.6)
            self.assertEqual(row["passive_net"], net)
            self.assertEqual(row["price_improvement"], 15.0)
            self.assertEqual(row["cost_saving"], 3.75)
            self.assertEqual(row["miss_effect"], miss)
            self.assertEqual(row["delta"], delta)
        self.assertEqual(result["per_known_ci"]["neutral_passive_net"], [-0.976, -0.976])
        self.assertEqual(result["per_known_ci"]["upper_delta"], [4.238, 4.238])

    def test_activation_and_changed_commissions(self):
        result = evaluate(self.frame())["results"]
        for case, fee in (("fee", 0.0), ("primary", 1.25), ("stress", 2.5)):
            ordinary = result["now"][case]
            late = result["delay"][case]
            self.assertEqual(ordinary["must"]["cost_saving"], 2 * fee)
            self.assertEqual(late["must"]["cost_saving"], fee)
            self.assertEqual(ordinary["all"], late["all"])
            self.assertEqual(ordinary["lower"], late["lower"])
            self.assertGreater(late["upper"]["delta"], ordinary["upper"]["delta"])
            self.assertEqual(late["must"]["market_net"], ordinary["must"]["market_net"])

    def test_idle_zero_and_unknown_support(self):
        frame = self.frame()
        frame.loc[0, "status"] = "tie"
        frame.loc[1, "status"] = "prior_gap"
        report = evaluate(frame)
        self.assertEqual(report["coverage"]["known"], 4)
        self.assertEqual(report["coverage"]["eligible"], 3)
        result = report["results"]["now"]["primary"]
        self.assertEqual(result["must"]["passive_net"], 0.0)
        self.assertEqual(result["must"]["market_net"], 3.84)
        self.assertEqual(result["per_known_ci"]["market_net"], [0.96, 0.96])
        unknown = evaluate(frame.assign(status="exit_gap"))
        item = unknown["results"]["now"]["primary"]
        self.assertEqual(item["draws_with_support"], 0)
        self.assertIsNone(item["per_known_ci"]["market_net"])

    def test_quarters_and_leave_one_month_out(self):
        x = self.frame()
        x.loc[0, "date"] = "2023-12-29"
        a = evaluate(x)
        b = evaluate(x.iloc[::-1])
        self.assertEqual(a, b)
        r = a["results"]["now"]["primary"]
        self.assertEqual(r["quarters"]["2023Q4"]["must"]["delta"], 6.25)
        self.assertEqual(r["quarters"]["2024Q1"]["known"], 4)
        self.assertEqual(r["without_month"]["must"]["passive_net"], [-7.47, 2.53])

    def test_invalid_matching_and_fill_transitions(self):
        x = self.frame()
        for bad in (
            pd.concat([x, x]),
            x.assign(side=0),
            x.assign(level=1.0),
            x.assign(market_gross=99),
            x.assign(real_delay="none"),
            x.assign(real_delay="must"),
            x.assign(status="unknown"),
            x.assign(real_gross=0),
        ):
            with self.assertRaises(ValueError):
                evaluate(bad)
