"""Synthetic response decisions and fixed calendar comparisons only."""

import json
import unittest
from unittest.mock import patch

from tests.test_m22_stats import DAYS, HAS_RESEARCH, calendars, scoring

if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m23_stats as audit


def tables():
    entries, paths, instructions = scoring()
    # A long breakout at the pre-open high, then a failed downward break.
    entries = entries.assign(rule=1, kind=np.where(entries.d == 1, "pre", "open"))
    scores = instructions.assign(
        full_side=1,
        base_side=entries.d.eq(1).astype(int),
        predicted_gross=np.where(entries.d == 1, 7.5, 3.72),
        prior_gross=1,
    )
    return entries, paths.assign(trail_gap=False), scores


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ResponseAudit(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_unfunded_and_funded_are_separate(self):
        daily, mirror = calendars()
        result = audit.stats(DAYS, daily, *tables(), mirror)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["seed"], 23023)
        self.assertEqual(result["recent_dates"], 3)
        r = result["books"]["full_dynamic"]["6"]
        self.assertEqual(r["recent_n"], 6)
        self.assertEqual(r["recent_daily"], 12.5 / 3)
        self.assertEqual(r["recent_mean_entries"], 2)
        self.assertEqual(r["recent_one_to_three"], 3)
        primary = result["primary"]["comparisons"]
        self.assertEqual(set(primary), {"cash", "base_dynamic", "full_static", "mirror_dynamic"})
        self.assertEqual(primary["mirror_dynamic"]["6"]["net"], 1.75)
        self.assertEqual(primary["cash"]["6"]["net"], 10)
        self.assertNotIn("full_trail", result["books"])
        base = result["directions"]["6"]
        self.assertEqual(base["all"]["n"], 2)
        self.assertEqual(base["all"]["paired"], 2)
        self.assertEqual(base["pre"], base["follow"])
        self.assertEqual(base["open"], base["fade"])
        # The two sides swap +$11.25 and -$5.00 before costs.
        self.assertAlmostEqual(base["all"]["rule_gross"], 3.125)
        self.assertAlmostEqual(base["all"]["rule_net"], 3.125 - 3.72)
        self.assertAlmostEqual(base["all"]["margin"], 0)
        self.assertAlmostEqual(base["pre"]["margin"], 16.25)
        self.assertAlmostEqual(base["all"]["avoided_losses"], 8.72)
        self.assertEqual(base["all"]["missed_gains"], 0)
        self.assertAlmostEqual(base["all"]["learned_net"], (11.25 - 3.72) / 2)
        self.assertAlmostEqual(base["all"]["kept_net"], 11.25 - 3.72)
        self.assertAlmostEqual(result["directions"]["12"]["all"]["rule_net"], 3.125 - 6.22)
        forecast = result["forecast"]["all"]
        self.assertAlmostEqual(forecast["mse"], ((11.25 - 7.5) ** 2 + (-5 - 3.72) ** 2) / 2)
        self.assertAlmostEqual(forecast["zero_mse"], (11.25**2 + 5**2) / 2)
        self.assertAlmostEqual(forecast["prior_mse"], (10.25**2 + 6**2) / 2)

    def test_direction_requires_both_sides_but_regression_uses_prescribed_only(self):
        e, p, s = tables()
        missing = p.date.eq(DAYS[2]) & p.delay.eq(6) & p.side.eq(-1)
        p.loc[missing, ["trail_gross", "trail_net"]] = np.nan
        report = audit._diagnostics(DAYS, e, p, s)
        self.assertEqual(report["directions"]["6"]["all"]["paired"], 1)
        self.assertEqual(report["directions"]["6"]["all"]["missing_mirror"], 1)
        self.assertEqual(report["forecast"]["all"]["paired"], 2)
        self.assertIsNone(report["directions"]["6"]["open"]["margin"])
        self.assertEqual(report["directions"]["12"]["all"]["paired"], 2)

    def test_no_fit_and_vetoed_gain(self):
        e, p, s = tables()
        s = s.assign(predicted_gross=np.nan, prior_gross=np.nan, base_side=0)
        result = audit._diagnostics(DAYS, e, p, s)
        self.assertIsNone(result["forecast"]["all"]["mse"])
        self.assertEqual(result["forecast"]["all"]["without_forecast"], 2)
        r = result["directions"]["6"]["all"]
        self.assertAlmostEqual(r["missed_gains"], 7.53)
        self.assertEqual(r["learned_net"], 0)
        self.assertIsNone(r["kept_net"])

    def test_unknown_mirror_blocks_entire_joint_family(self):
        daily, mirror = calendars()
        mask = mirror.policy.isin(["full_trail", "full_dynamic"]) & mirror.date.eq(DAYS[-1])
        mirror.loc[mask, ["net_cents", "n"]] = pd.NA
        report = audit._portfolios(DAYS, daily, mirror)
        self.assertIsNone(report["books"]["mirror_dynamic"]["6"]["recent_daily"])
        self.assertIsNone(report["primary"]["all_positive_lower"])
        self.assertIsNone(report["primary"]["comparisons"]["cash"]["6"]["simultaneous_lower"])
        self.assertTrue(report["matched"]["available"])

    def test_incorrect_side_timing_or_cost_rejected(self):
        e, p, s = tables()
        for paths, scores in [
            (p, s.assign(full_side=-1)),
            (p, s.assign(base_side=1)),
            (p, s.assign(n_short_trail=0)),
            (p.assign(touch_s=4200), s),
            (p.assign(trail_net=100), s),
            (p.iloc[:-1], s),
        ]:
            with self.assertRaises(ValueError):
                audit._diagnostics(DAYS, e, paths, scores)
