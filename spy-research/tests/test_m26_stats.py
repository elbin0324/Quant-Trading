"""Synthetic overnight proposals. Distinguish loss avoidance from a profitable account."""

import json
import unittest
from unittest.mock import patch

from tests.test_m21_stats import DAYS, HAS_RESEARCH, daily
from tests.test_m25_stats import proposals

if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m26_stats as audit


def inputs():
    events, p, s = proposals()
    events["s"] -= 50380
    events["nq_delta"] = [-8, 5, 0]
    events["prev_mark"] = [24001, 23999, 24000]
    events["open_mark"] = 24001
    events["d"] = [1, 0, 0]
    events["open_side"] = [0, 1, 1]
    s["s"] = events.s
    s["full_side"] = events.d
    s["base_side"] = events.open_side
    p["s"] -= 50380
    p["entry_s"] -= 50380
    p["endpoint_s"] = p.s + 7201
    # Every possible long loses before costs. The primary only trades on the smallest loss.
    p["endpoint"] = p.entry - np.where(p.date.eq(DAYS[1]), 1, 5)
    p["static_reason"] = "time"
    p["static_gross"] = 125 * p.side * (p.endpoint - p.entry)
    p["trail_gross"] = p.static_gross - 125
    for leg in ("static", "trail"):
        p[leg + "_net"] = p[leg + "_gross"] - p.delay.map(audit.timed.COST)
    rows = daily()
    books = []
    for long in (False, True):
        block = rows.copy()
        block[["n", "net_cents"]] = 0
        block.loc[block.matched_dynamic_cents.notna(), "matched_dynamic_cents"] = 0
        for i, r in block.iterrows():
            price = r.policy.startswith("base")
            valid = r.date in DAYS[1:4] and (not price if long else price == (r.date != DAYS[1]))
            if not valid:
                continue
            action = p[p.date.eq(r.date) & p.side.eq(1) & p.delay.eq(r.scenario)].iloc[0]
            key = "static_net" if "static" in r.policy or "fixed" in r.policy else "trail_net"
            block.loc[i, ["n", "net_cents"]] = [1, action[key]]
            if pd.notna(r.matched_dynamic_cents):
                block.loc[i, "matched_dynamic_cents"] = action.trail_net
        block["contracts"] = block.n
        block["cost_cents"] = block.n * block.scenario.map(audit.timed.COST)
        block["gross_cents"] = block.net_cents + block.cost_cents
        books.append(block)
    return *books, events, p, s


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class OvernightAudit(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_skipping_two_losing_dates_does_not_pass_cash(self):
        r = audit.stats(DAYS, *inputs())
        json.dumps(r, allow_nan=False)
        self.assertEqual(r["seed"], 26026)
        self.assertEqual(r["slots"], 3)
        self.assertEqual(r["first_slot"], DAYS[1])
        main = r["economics"]["6"]["all"]
        self.assertEqual(main["nq"]["active"], 1)
        self.assertEqual(main["nq"]["declined"], 2)
        self.assertAlmostEqual(main["nq"]["net"], -4.97)
        self.assertAlmostEqual(main["nq"]["uninterrupted"]["fill_to_end"], -1.25)
        self.assertAlmostEqual(main["joint"]["avoided_losses"], 19.94)
        self.assertAlmostEqual(main["joint"]["nq_minus_long"], 19.94 / 3)
        self.assertAlmostEqual(main["joint"]["nq_net"], -4.97 / 3)
        self.assertEqual(main["joint"]["missed_gains"], 0)
        self.assertTrue(r["conclusion"]["beats_active_controls_both_delays"])
        self.assertFalse(r["conclusion"]["positive_net_both_delays"])
        self.assertFalse(r["conclusion"]["all_positive_lower"])

    def test_changed_positions_and_paired_routes(self):
        r = audit.stats(DAYS, *inputs())
        a = r["admission"]["6"]
        self.assertEqual(a["long_static"]["shared"], 1)
        self.assertEqual(a["long_static"]["other_only"], 2)
        self.assertEqual(a["base_static"]["nq_only"], 1)
        self.assertAlmostEqual(a["base_static"]["net"], 19.94 - 4.97)
        self.assertAlmostEqual(a["full_dynamic"]["shared_difference"], 1.25)
        for key, row in a.items():
            self.assertEqual(row["net"], r["primary"]["comparisons"][key]["6"]["net"])

    def test_unavailable_control_keeps_known_absolute(self):
        b, c, e, p, s = inputs()
        hit = c.policy.eq("full_static") & c.scenario.eq(12) & c.date.ge(DAYS[3])
        c.loc[hit, ["n", "net_cents", "matched_dynamic_cents"]] = pd.NA
        r = audit.stats(DAYS, b, c, e, p, s)
        self.assertFalse(r["admission"]["12"]["long_static"]["available"])
        self.assertFalse(r["conclusion"]["positive_net_both_delays"])
        self.assertIsNone(r["conclusion"]["beats_active_controls_both_delays"])
        self.assertIsNone(r["conclusion"]["all_positive_lower"])

    def test_horizon_and_anchor_mismatch(self):
        b, c, e, p, s = inputs()
        for z in [e.assign(nq_delta=0), e.assign(prev_mark=0), e.assign(open_side=0)]:
            with self.assertRaises(ValueError):
                audit._signals(DAYS, z, s)
        with self.assertRaises(ValueError):
            audit.stats(DAYS, b, c, e, p.assign(endpoint_s=p.s + 1800), s)
        mask = b.policy.eq("full_static") & b.date.eq(DAYS[1])
        b.loc[mask, ["net_cents", "gross_cents"]] += 125
        with self.assertRaises(ValueError):
            audit.stats(DAYS, b, c, e, p, s)
