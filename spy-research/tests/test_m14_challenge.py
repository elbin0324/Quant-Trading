"""Hand checks for protected directional forecasts and matched approval timing."""

import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tests import test_m13_challenge as paths
    from tools import m14_challenge as m


DAYS = ["2025-01-02", "2026-08-03", "2026-09-01"]


def offer(s, long, short, x=0.2, day=0, pts=10):
    value = pts * 5 * x
    side = 1 if x >= 0 else -1
    return dict(
        paths.offer(s, long, short, side=side, date=DAYS[day]),
        pts=pts,
        d=-1,
        signed_r=x,
        market_r=0.1,
        clock_r=0.0,
        market_side=1,
        clock_side=1,
        p_long=value - 3.72,
        p_short=-value - 3.72,
        v14_side=side if abs(value) > 3.72 else 0,
        v13_signed_r=0,
        v13_best=-1,
        v13_side=0,
    )


def ledger(a):
    active = a.assign(v13_side=a.v14_side)
    return pd.concat(
        [paths.ledger(active).iloc[::-1], paths.ledger(active, scenario="both", prefix="z_")]
    )


@unittest.skipUnless(RESEARCH, "research dependencies")
class Challenge(unittest.TestCase):
    def test_signed_long_coordinates_own_stops_and_resampled_ratios(self):
        # D/R is +0.3 and -0.5. Both original approaches were negative.
        a = pd.DataFrame([offer(1, 20, -10), offer(1, -20, 30, x=-0.1, day=1)])
        result = m.challenge(a.iloc[::-1], ledger(a), DAYS)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["normal"]["late_2026"]["fills"]["n"], 1)
        normal = result["normal"]["all"]["fills"]
        loss = normal["signed_mse"]
        self.assertAlmostEqual(loss["model"], 0.085)
        self.assertAlmostEqual(loss["zero"], 0.17)
        self.assertAlmostEqual(loss["vs_v13"], -0.085)
        self.assertAlmostEqual(loss["vs_market"], -0.115)
        self.assertAlmostEqual(normal["slope"]["model"], 2.2)
        np.testing.assert_allclose(normal["slope"]["model_ci"], [1.5, 5])
        pair = normal["paired"]
        self.assertEqual((pair["n"], pair["changed_clock"]), (2, 1))
        self.assertAlmostEqual(pair["vs_v13"], 15)
        self.assertAlmostEqual(pair["vs_clock"], 25)
        self.assertAlmostEqual(pair["vs_market"], 25)
        self.assertAlmostEqual(pair["net"], 21.28)
        self.assertAlmostEqual(pair["common_gross"], 5)
        self.assertAlmostEqual(pair["directional_error"], 12.5)
        self.assertAlmostEqual(normal["forecast"]["bias"], -17.5)
        stress = result["both"]["all"]["fills"]
        self.assertAlmostEqual(stress["paired"]["fee_change"], 2.5)
        self.assertAlmostEqual(stress["forecast"]["bias"], -15)

    def test_equal_count_placebo_conditions_on_side_stop_cash_and_date(self):
        a = pd.DataFrame(
            [
                offer(1, 20, -10),
                offer(2, 10, -20, x=3.72 / 50),  # Exactly at cost, not approved.
                offer(3, 1000, 500, x=-0.01),
                offer(4, 1000, 500, x=0, pts=10.25),
                offer(5, 1000, 500, x=0, day=1),
                offer(60000, 1000, 500, x=0),
                offer(6, 30, -10, pts=15.25),  # No comparison in this cell.
            ]
        )
        normal = m.challenge(a, ledger(a), DAYS)["normal"]["all"]
        self.assertEqual(normal["calibration"]["nonpositive"]["n"], 5)
        self.assertEqual(normal["active"]["n"], 2)
        timing = normal["selection"]
        self.assertEqual(timing["varied"]["n"], 1)
        self.assertAlmostEqual(timing["varied"]["lift"], 5)
        self.assertAlmostEqual(timing["all"]["lift"], 2.5)
        self.assertIsNone(timing["all"]["lift_ci"])

    def test_unavailable_alternative_cancel_and_no_directional_mass(self):
        a = pd.DataFrame([offer(1, 0, 0), offer(2, 20, np.nan), offer(3, np.nan, -5)])
        for side in ("long", "short"):
            a.loc[0, f"n_{side}_net"] = 0
            a.loc[0, f"n_{side}_reason"] = "cancel"
        result = m.challenge(a, ledger(a), DAYS)["normal"]
        active = result["all"]["active"]
        self.assertEqual((active["n"], active["canceled"], active["unresolved"]), (3, 1, 1))
        self.assertEqual(active["forecast"]["n"], 2)
        self.assertEqual(active["signed_mse"]["n"], 1)
        self.assertEqual(active["paired"]["n"], 1)
        self.assertIsNone(active["paired"]["capture"])
        self.assertEqual(result["all"]["fills"]["n"], 1)
        self.assertEqual(result["all"]["fills"]["paired"]["n"], 0)
        self.assertIsNone(result["late_2026"]["all"]["slope"]["model"])

    def test_reject_gate_side_calendar_and_ledger_mismatches(self):
        a = pd.DataFrame([offer(1, 20, -10)])
        orders = ledger(a)
        for bad in (
            a.assign(v14_side=0),
            a.assign(market_r=np.nan),
            a.assign(clock_side=-1),
            a.assign(v13_best=1),
            a.assign(p_long=4),
            pd.concat([a, a]),
        ):
            with self.assertRaises(ValueError):
                m.challenge(bad, orders, DAYS)
        with self.assertRaisesRegex(ValueError, "calendar"):
            m.challenge(a, orders, DAYS[1:])
        with self.assertRaisesRegex(ValueError, "Ledger"):
            m.challenge(a, orders.assign(side=-1), DAYS)

    def test_reproduce_from_public_inputs(self):
        a = pd.DataFrame([offer(1, 15, 5), offer(2, -20, 30, x=-0.1, day=1)])
        orders = ledger(a)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a.to_csv(root / "offers.csv.gz", index=False)
            orders.to_csv(root / "ledger.csv.gz", index=False)
            (root / "summary.json").write_text(json.dumps({"days": DAYS}))
            self.assertEqual(m.published(root), m.challenge(a, orders, DAYS))
