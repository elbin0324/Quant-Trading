"""Known dollars, rejection labels and side-specific paths for V16."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m16_stats as stats
    from tools.m13_challenge import Months
    from tools.m16_stats import _join, study

DAYS = ["2024-01-02", "2025-01-02", "2025-02-03", "2026-08-03"]


def panel():
    a = pd.DataFrame(
        dict(
            date=DAYS,
            s=1,
            d=-1,
            hit_side=[-1, -1, -1, 0],
            q_result=["reject", "break", "expiry", "unknown"],
            geometry_reject=0.4,
            structure_reject=0.45,
            full_reject=[0.6, 0.5, 0.3, 0.6],
            hit_gross=[8, 8, 8, 1],
            direct_gross=1,
        )
    )
    for p in ("n", "z"):
        a[p + "_gross"] = [-6.25, 8.75, 1.25, -2.5]
        a[p + "_split_reason"] = "time"
        for side, pay in (("follow", 10), ("fade", -5)):
            a[f"wide_{p}_{side}_gross"] = float(pay)
            a[f"wide_{p}_{side}_reason"] = "time"
    for path, common in (("early", 0), ("wide", 4)):
        for arm, advantage in (("geometry", 0), ("structure", -5), ("full", 3)):
            name = f"{path}_{arm}_"
            a[name + "common"] = common
            a[name + "direction"] = advantage
            a[name + "side"] = -np.sign(advantage) if common + abs(advantage) > 3.72 else 0
    return a


def score(a):
    stats.validate(a)
    return stats.diagnostics(a, Months(DAYS, a.date))


@unittest.skipUnless(RESEARCH, "research dependencies")
class Matched(unittest.TestCase):
    def test_wide_mse_prices_both_independent_exits_and_ties(self):
        a = panel()
        data = score(a)
        wide = data["wide"]["normal"]
        # Realized gross on follow and fade is +10 and -5. Full forecasts +7 and +1.
        self.assertAlmostEqual(wide["mse"]["full"], (3**2 + 6**2) / 2)
        self.assertAlmostEqual(wide["mse"]["zero"], (10**2 + 5**2) / 2)
        self.assertAlmostEqual(wide["mse"]["full_vs_geometry"], (9 + 36 - 36 - 81) / 2)
        self.assertEqual(wide["approvals"]["geometry"]["n"], 0)
        self.assertAlmostEqual(wide["preferred"]["geometry"], 2.5 - 3.72)
        self.assertEqual(wide["approvals"]["structure"]["buy"], 4)
        self.assertEqual(wide["approvals"]["full"]["follow"], 4)
        self.assertAlmostEqual(wide["approvals"]["structure"]["net"], -5 - 3.72)
        self.assertAlmostEqual(data["wide"]["stress"]["approvals"]["full"]["net"], 10 - 6.22)
        early = data["early"]["normal"]
        self.assertAlmostEqual(early["mse"]["full"], ((a.n_gross - 3) ** 2).mean())
        self.assertAlmostEqual(early["mse"]["v15_direct"], ((a.n_gross - 1) ** 2).mean())
        self.assertEqual(early["approvals"]["full"]["n"], 0)

    def test_classifier_includes_expiries_and_charges_missed_winners(self):
        data = study(panel(), DAYS)
        json.dumps(data, allow_nan=False)
        self.assertEqual((data["recent"]["n"], data["no_volume"]["n"]), (3, 1))
        summary = data["all"]["rejection"]["all"]
        self.assertEqual((summary["n"], summary["unknown"], summary["expiries"]), (3, 1, 1))
        self.assertAlmostEqual(summary["full"], (0.4**2 + 0.5**2 + 0.3**2) / 3)
        self.assertAlmostEqual(summary["geometry"], (0.6**2 + 0.4**2 + 0.4**2) / 3)
        veto = data["all"]["veto"]["normal"]
        self.assertEqual((veto["n"], veto["kept"], veto["vetoed"]), (3, 1, 2))
        self.assertEqual((veto["avoided_losses"], veto["foregone_gains"]), (9.97, 5.03))
        self.assertAlmostEqual(veto["delta"], 4.94 / 3)
        self.assertAlmostEqual(veto["retained"], -2.47 / 3)
        self.assertAlmostEqual(veto["keep"]["net"], -2.47)
        self.assertEqual(veto["skip"]["by_outcome"]["reject"]["net_sum"], -9.97)
        self.assertEqual(data["all"]["veto"]["stress"]["delta_sum"], 9.94)
        self.assertIsNone(data["no_volume"]["veto"]["normal"]["delta"])

    def test_missing_and_canceled_distinct_tolerance_and_actual_pay(self):
        a = panel()
        a.loc[0, ["n_split_reason", "n_gross"]] = ["cancel", 0]
        a.loc[1, ["n_split_reason", "n_gross"]] = ["unresolved", np.nan]
        a.loc[0, ["wide_n_fade_reason", "wide_n_fade_gross"]] = ["unresolved", np.nan]
        a.loc[2, "full_reject"] = 0.4 + 5e-13
        data = score(a)
        self.assertEqual(data["early"]["normal"]["mse"]["n"], 2)
        self.assertEqual(data["wide"]["normal"]["mse"]["n"], 3)
        self.assertEqual(data["wide"]["normal"]["approvals"]["full"]["known"], 4)
        self.assertEqual(data["wide"]["normal"]["approvals"]["structure"]["known"], 3)
        veto = data["veto"]["normal"]
        self.assertEqual((veto["known"], veto["unresolved"], veto["canceled"]), (2, 1, 1))
        self.assertEqual((veto["kept"], veto["vetoed"], veto["delta"]), (1, 2, 0))
        self.assertAlmostEqual(veto["baseline"], -2.47 / 2)

    def test_visits_and_decisions_must_match(self):
        a = panel()
        for wrong in (
            a.assign(wide_full_side=1),
            a.assign(early_geometry_common=5),
            a.assign(full_reject=1.1),
            a.assign(hit_side=1),
            a.assign(n_split_reason="cancel"),
        ):
            with self.assertRaises(ValueError):
                score(wrong)
        keys = a[["date", "s", "d"]]
        with self.assertRaises(ValueError):
            _join(a, keys.iloc[:-1])
        with self.assertRaises(ValueError):
            _join(a, pd.concat([keys, keys]))
        with self.assertRaises(ValueError):
            study(a, DAYS[:-1])
