"""Hand calculations for the Model 13 directional and selection controls."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m13_challenge as m


def offer(s, long, short, *, side=1, rule=1, predicted=1, active=True, date="2025-01-02"):
    out = dict(
        date=date,
        s=s,
        d=1,
        stage=0,
        trigger=s + 30,
        kind="break",
        rule=rule,
        pts=8,
        best_side=side,
        v13_side=side if active else 0,
        p_long=predicted - (side < 0),
        p_short=predicted - (side > 0),
    )
    for prefix, fee in (("n_", 3.72), ("z_", 6.22)):
        for leg, gross in (("long_", long), ("short_", short)):
            field = prefix + leg
            reason = "time" if np.isfinite(gross) else "unresolved"
            out[field + "reason"] = reason
            out[field + "gross"] = gross
            out[field + "net"] = round(gross - fee, 2)
    return out


def ledger(offers, *, scenario="normal", prefix="n_"):
    active = offers[offers.v13_side != 0]
    rows = active[m.ID].assign(policy="model", scenario=scenario, side=active.best_side)
    for key in ("net", "reason"):
        rows[key] = np.where(
            active.best_side > 0,
            active[prefix + "long_" + key],
            active[prefix + "short_" + key],
        )
    return rows


@unittest.skipUnless(RESEARCH, "research dependencies")
class Challenge(unittest.TestCase):
    def test_asymmetric_stops_price_both_sides_and_two_exact_placebos(self):
        a = pd.DataFrame(
            [
                offer(1, 20, -10),
                offer(2, 10, 15, side=-1, predicted=0),
                offer(3, -30, 40, active=False, predicted=7.44),
                offer(4, 10, -10, date="2025-02-03", side=-1, rule=-1, predicted=8),
            ]
        )
        orders = pd.concat([ledger(a).iloc[::-1], ledger(a, scenario="both", prefix="z_")])
        result = m.challenge(a, orders, [*a.date.unique(), "2026-01-02"])
        json.dumps(result, allow_nan=False)
        normal = result["normal"]["all"]
        self.assertEqual(normal["all"]["n"], 4)
        self.assertEqual(normal["economic"]["n"], 3)
        self.assertEqual(normal["active"]["n"], 3)
        self.assertEqual(normal["active"]["positive_share"], 2 / 3)
        self.assertEqual(normal["fills"]["positive"], 2)
        paired = normal["fills"]["paired"]
        self.assertAlmostEqual(paired["net"], 13.84 / 3)
        self.assertAlmostEqual(paired["coin"], 6.34 / 3)
        self.assertAlmostEqual(paired["vs_coin"], 7.5 / 3)
        self.assertAlmostEqual(paired["vs_rule"], 5 / 3)
        self.assertAlmostEqual(normal["conflicts"]["vs_rule"], 5)
        self.assertAlmostEqual(paired["capture"], 17.5 / 27.5)
        self.assertAlmostEqual(paired["break_even"], 0.5 - 6.34 / 55)
        self.assertAlmostEqual(paired["capture"] - paired["break_even"], paired["margin"])
        self.assertEqual(paired["capture_ci"], [0, 1])
        self.assertEqual(paired["mixed_entries"], 2)
        self.assertAlmostEqual(paired["vs_mix"], 17.5 / 3)
        timing = normal["timing"]["varied"]
        self.assertEqual(timing["n"], 2)
        self.assertAlmostEqual(timing["actual"], 17.5 - 3.72)
        self.assertAlmostEqual(timing["placebo"], 5 / 3 - 3.72)
        self.assertAlmostEqual(normal["timing"]["all"]["lift"], timing["lift"] * 2 / 3)
        self.assertEqual(normal["calibration"]["all"]["to_7.44"]["n"], 1)
        self.assertEqual(normal["calibration"]["all"]["nonpositive"]["n"], 1)
        self.assertIsNone(result["normal"]["2026"]["fills"]["positive_share"])
        stress = result["both"]["all"]["fills"]
        self.assertAlmostEqual(stress["paired"]["net"], paired["net"] - 2.50)
        self.assertEqual(stress["positive"], normal["fills"]["positive"])

    def test_cancel_unresolved_and_missing_alternative_are_distinct(self):
        a = pd.DataFrame(
            [
                offer(1, 10, np.nan),
                offer(2, np.nan, 20),
                offer(3, 0, 0),
                offer(4, -5, -5),
            ]
        )
        for leg in ("long_", "short_"):
            a.loc[2, "n_" + leg + "reason"] = "cancel"
            a.loc[2, "n_" + leg + "net"] = 0
        result = m.challenge(a, ledger(a), list(a.date.unique()))
        normal = result["normal"]["all"]
        active = normal["active"]
        self.assertEqual(active["canceled"], 1)
        self.assertEqual(active["unresolved"], 1)
        self.assertEqual(active["paired"]["n"], 2)
        self.assertEqual(active["forecast"]["n"], 3)
        self.assertAlmostEqual(active["forecast"]["realized"], (6.28 - 8.72) / 3)
        fills = normal["fills"]
        self.assertEqual(fills["n"], 2)
        self.assertEqual(fills["paired"]["n"], 1)
        self.assertEqual(fills["paired"]["accuracy"], 0.5)
        self.assertIsNone(fills["paired"]["capture"])
        self.assertIsNone(fills["forecast"]["bias_ci"])
        self.assertEqual(result["both"]["all"]["fills"]["n"], 0)

    def test_placebos_never_cross_clock_or_rule(self):
        a = pd.DataFrame(
            [
                offer(1, 10, -10),
                offer(2, 100, -100, rule=-1, active=False),
                offer(60000, 40, -40, active=False),
                offer(60001, 20, -20, side=-1),
            ]
        )
        result = m.challenge(a, ledger(a).iloc[:1], list(a.date.unique()))
        normal = result["normal"]["all"]
        self.assertAlmostEqual(normal["timing"]["all"]["lift"], -15)
        self.assertEqual(normal["active"]["paired"]["mixed_entries"], 0)
        self.assertEqual(normal["fills"]["n"], 1)

    def test_reject_duplicate_or_mismatched_decisions_and_fees(self):
        a = pd.DataFrame([offer(1, 10, -10)])
        day, b = list(a.date.unique()), ledger(a)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            m.challenge(pd.concat([a, a]), b, day)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            m.challenge(a, pd.concat([b, b]), day)
        for changes in (dict(side=-1), dict(trigger=60000), dict(net=10)):
            with self.assertRaisesRegex(ValueError, "Ledger"):
                m.challenge(a, b.assign(**changes), day)
        with self.assertRaisesRegex(ValueError, "costs"):
            m.challenge(a.assign(n_short_net=-10), b, day)
        with self.assertRaisesRegex(ValueError, "calendar"):
            m.challenge(a, b, ["2026-01-02"])
