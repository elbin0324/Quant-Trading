"""Distinguish extra contracts, an early sale and displaced opportunities."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m21_reconcile import verify
    from quant.m21_risk import risk
    from tests.test_m21_account import DAYS, data, tape


def compare(ledger, level="split"):
    return risk(ledger)["comparisons"][f"full_{level}240_vs_full_{level}120"]["6"]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Risk(unittest.TestCase):
    def test_extra_runners_lose_while_partial_helps(self):
        moves = {100: 0, 106: 0, 112: 0, 115: 52, 118: 70, 121: 20, 124: 16, 127: -15}
        for direction in (1, -1):
            raw = tape(moves, direction)
            e, p, s, load = data({DAYS[0]: raw}, ((100, 50),), side=direction)
            ledger, _, _ = replay(DAYS, e, p, s, load)
            r = compare(ledger)
            self.assertEqual(r["qty_change"], 2)
            self.assertEqual((r["partial_switches"], r["partial_distinct"]), (1, 1))
            self.assertEqual(r["size_gross_cents"], -2 * 15 * 125)
            self.assertEqual(r["size_cost_cents"], 2 * 372)
            self.assertEqual(r["size_cents"], -4494)
            self.assertEqual(r["partial_cents"], 35 * 125)
            self.assertEqual(r["delta_cents"], -119)
            self.assertEqual(compare(ledger, "runner")["delta_cents"], -4494)

    def test_newly_eligible_single_lot(self):
        ledger, _, _ = replay(DAYS, *data(clocks=((100, 94),)))
        r = compare(ledger)
        self.assertEqual((r["added"], r["added_over_old_cap"]), (1, 1))
        self.assertEqual(r["delta_cents"], r["added_over_old_cap_cents"])
        self.assertEqual(r["size_cents"], 0)

    def test_budget_displaces_opportunity(self):
        moves = {100: 0, 106: 0, 112: 0, 115: -90, 118: -95, 121: -100, 124: -75, 127: -50}
        signals = ((100, 60), (133, 60))
        ledger, _, _ = replay(DAYS, *data({DAYS[0]: tape(moves)}, signals))
        r = compare(ledger)
        self.assertEqual((r["common"], r["displaced"]), (1, 1))
        self.assertEqual(r["displaced_new_status"], {"loss_budget": 1})
        self.assertEqual(r["delta_cents"], r["size_cents"] - r["displaced_cents"])

    def test_unknown_and_invalid_cash(self):
        ledger, _, _ = replay(DAYS, *data({DAYS[0]: tape(until=121)}))
        self.assertIsNone(compare(ledger)["delta_cents"])
        ledger, _, _ = replay(DAYS, *data())
        changed = ledger.copy()
        changed.loc[changed.policy == "full_split240", "net_cents"] += 125
        with self.assertRaises(ArithmeticError):
            compare(changed)
        with self.assertRaises(ValueError):
            compare(ledger[ledger.policy != "full_runner240"])

    def test_both_unconditional_trailing_horizons(self):
        e, _, s, loader = data(clocks=((100, 60),))
        for k in s.filter(like="trail"):
            s[k] = 1
        for horizon in (600, 1800):
            p = paths(DAYS[0], loader(DAYS[0]), e, horizon=horizon)
            outputs = replay(DAYS, e, p, s, loader, deterministic=True)
            verify(DAYS, e, p, s, *outputs, horizon=horizon, deterministic=True)
            a, b = (outputs[2]["policies"][k] for k in ("full_dynamic", "full_trail"))
            self.assertEqual(a, b)
            ledger = outputs[0]
            self.assertTrue(ledger.due_s.eq(100 + horizon).all())
            self.assertTrue(pd.isna(ledger.touch_s).all())
            with self.assertRaises(ValueError):
                verify(DAYS, e, p, s, *outputs, horizon=2400 - horizon, deterministic=True)
        with self.assertRaises(ValueError):
            replay(DAYS, e, p, s, loader)
        with self.assertRaises(ValueError):
            replay(DAYS, e, p, s.assign(n_long_trail=0), loader, deterministic=True)
