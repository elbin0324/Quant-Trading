"""Paired and unpaired sensitivity arithmetic from public records."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import pandas as pd

    from tools.m12_stress import study


def example(number, side, slow, scenarios=("normal", "both")):
    trigger = 56000 + 1000 * number
    keys = dict(date="2026-01-05", s=trigger, d=side, stage=0, trigger=trigger)
    labels, ledger = dict(keys), []
    for scenario, delay, cost, prefix, price in (
        ("normal", 6, 3.72, "n", 5000),
        ("both", 12, 6.22, "z", slow),
    ):
        if price is None:
            r = dict(
                entry=None,
                entry_s=None,
                exit=None,
                exit_s=trigger + 24,
                gross=0,
                net=0,
                reason="cancel",
            )
            cost = 0
        else:
            gross = 5 * side * (5001 - price)
            r = dict(
                entry=price,
                entry_s=trigger + delay,
                exit=5001,
                exit_s=trigger + 600,
                gross=gross,
                net=round(gross - cost, 2),
                reason="time",
            )
        for name, value in r.items():
            if name.startswith("entry"):
                labels[f"{prefix}_{name}"] = value
            else:
                for direction in ("long", "short"):
                    match = (direction == "long") == (side == 1)
                    labels[f"{prefix}_{direction}_{name}"] = value if match else None
        if scenario in scenarios:
            ledger.append(dict(keys, policy="v12", scenario=scenario, side=side, cost=cost, **r))
    return labels, ledger


@unittest.skipUnless(RESEARCH, "research extra")
class Stress(unittest.TestCase):
    def test_union_reprices_dropped_orders_and_includes_new_orders(self):
        a, b = example(0, 1, 5001)
        c, d = example(1, -1, 5002, ("normal",))
        e, f = example(2, 1, 5002, ("both",))
        r = study(pd.DataFrame(f + b + d), pd.DataFrame([c, e, a]))
        self.assertEqual(r["actual"]["ordinary"], -7.44)
        self.assertEqual(r["actual"]["stress"], -17.44)
        self.assertEqual(r["fixed"]["cost_only"], -12.44)
        self.assertEqual(r["fixed"]["delay_only"], -2.44)
        self.assertEqual(r["fixed"]["both"], -7.44)
        self.assertEqual(r["fixed_effects"]["entry_price"], 5)
        self.assertEqual(r["routing"]["shared"]["total"], -7.50)
        self.assertEqual(r["routing"]["stress_net_dropped"], -1.22)
        self.assertEqual(r["routing"]["stress_net_added"], -11.22)
        self.assertEqual(r["routing"]["change"], -10)
        self.assertEqual(r["actual"]["change"], -10)

    def test_cancel_changes_fee_count(self):
        a, b = example(0, 1, None)
        r = study(pd.DataFrame(b), pd.DataFrame([a]))
        self.assertEqual(r["fixed"]["interaction"], 2.50)
        self.assertEqual(r["fixed"]["delay_only"], 0)
        self.assertEqual(r["fixed_effects"]["changed_fill_gross"], -5)
        self.assertEqual(r["fixed_effects"]["fees"], 3.72)
        self.assertEqual(r["actual"]["change"], -1.28)

    def test_bad_pairing_and_payment_are_rejected(self):
        a, b = example(0, 1, 5001)
        with self.assertRaises(ValueError):
            study(pd.DataFrame(b + b), pd.DataFrame([a]))
        with self.assertRaises(ValueError):
            study(pd.DataFrame(b), pd.DataFrame([a | {"n_long_net": 20}]))
        with self.assertRaises(ValueError):
            study(pd.DataFrame(b).assign(cost=0), pd.DataFrame([a]))


if __name__ == "__main__":
    unittest.main()
