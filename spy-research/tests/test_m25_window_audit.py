"""Independent rolling audit checks using manufactured observations only."""

import unittest
from types import SimpleNamespace

from tests.test_m21_stats import HAS_RESEARCH

if HAS_RESEARCH:
    import numpy as np

    from tools import m25_window_audit as audit


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class RollingValidation(unittest.TestCase):
    def test_sold_lot_remains_flat_through_market_reversal(self):
        t = np.array([0, 6, 9, 12, 15])
        p = np.array([24000, 24000, 24020, 23990, 24001])
        path = SimpleNamespace(entry_s=6, entry=24000, entry_gap=False, delay=6, side=1)
        sales = {"early": (9, 24020, False), "trail": (15, 24001, False)}
        r = audit._mark(t, p, path, sales, "trail", 3, True)
        # At 9s all three legs gained 20 ticks. The early sale then banks
        # 20, offsetting two open ten-tick losses at 12s.
        self.assertEqual(r, (15, False, 22 * 125 - 1116, -1116, 60 * 125 - 1116, 60 * 125))
        sales["early"] = (9, 24021, False)
        with self.assertRaises(ValueError):
            audit._mark(t, p, path, sales, "trail", 3, True)

    def test_review_preserves_prior_and_simultaneous_orders(self):
        reviewed = SimpleNamespace(
            flatten=1,
            predicted_gain=0,
            eligible=True,
            review_s=60,
            flat_exit_s=66,
            flat_exit=24009,
            flat_gap=False,
        )
        sale = SimpleNamespace(early_trigger_s=60, entry_s=6)
        for arm in ("early", "trail", "static"):
            for k, v in (("exit_s", 72), ("exit", 24010), ("gap", False)):
                setattr(sale, f"{arm}_{k}", v)
        prices = audit._sales(sale, reviewed)
        self.assertEqual(prices["early"][0], 72)
        self.assertEqual(prices["trail"][0], 66)
        sale.early_trigger_s = 63
        self.assertEqual(audit._sales(sale, reviewed)["early"][0], 66)
        self.assertEqual(audit._sales(sale, reviewed)["static"][0], 72)

    def test_starting_fresh_reopens_eligibility(self):
        first, second = "2021-01-04", "2021-02-01"
        leg = {(1, "trail", False): (15, False, -999000, -999000, 0, 999000)}
        retry = {(1, "trail", False): (21, False, 125, 0, 350, 225)}
        offers = {(first, 6): [(6, 2500, leg), (9, 2500, retry)], (second, 6): [(10, 2500, retry)]}
        run = audit._account([first, second], offers, 6, "full_dynamic")
        self.assertEqual((run["n"], run["floor_blocks"], run["net_cents"]), (1, 1, -999000))
        fresh = audit._account([second], offers, 6, "full_dynamic")
        self.assertEqual((fresh["n"], fresh["floor_blocks"], fresh["net_cents"]), (1, 0, 125))
        retry[1, "trail", False] = None
        with self.assertRaises(ValueError):
            audit._account([second], offers, 6, "full_dynamic")

    def test_exclude_partial_year_and_detect_modified_count(self):
        rows = [
            dict(partial=i == 2, net_cents=n, marked_drawdown_cents=100, floor_blocks=0)
            for i, n in enumerate((100, 101, -10000))
        ]
        data = audit._summary(rows)
        self.assertEqual(data["positive"], 2)
        self.assertEqual(data["median_net_cents"], 100.5)
        with self.assertRaises(ValueError):
            audit._compare(data, dict(data, positive=1), "Synthetic window")
