"""V22 comparisons with manufactured fills, including a separate short horizon."""

import json
import unittest
from unittest.mock import patch

from tests.test_m21_stats import DAYS, HAS_RESEARCH, daily, forecasts

if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m22_stats as audit


def calendars():
    panel = daily()
    mask = panel.policy.eq("full_dynamic")
    panel.loc[panel.policy.eq("full_trail"), "net_cents"] = panel.net_cents[mask].to_numpy()
    short = panel.copy()
    for name in ("full_dynamic", "full_trail"):
        use = panel.policy.eq(name)
        short.loc[use, "net_cents"] -= 25 * short.loc[use, "n"]
    return panel, short


def scoring():
    events, paths, scores = forecasts()
    paths["trail_gross"] = paths.trail_net + np.where(paths.delay.eq(6), 372, 622)
    for col in list(scores):
        if col.endswith("_trail"):
            scores[col] = 1
        elif col.endswith("_uplift"):
            del scores[col]
    return events, paths, scores


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ExtendedComparison(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_short_refit_and_trail_labels(self):
        panel, short = calendars()
        result = audit.stats(DAYS, panel, *scoring(), short)
        json.dumps(result, allow_nan=False)
        self.assertNotIn("full_trail", result["books"])
        self.assertEqual(result["books"]["short_dynamic"]["6"]["net"], 8.25)
        family = result["primary"]["comparisons"]
        self.assertEqual(set(family), {"cash", "base_dynamic", "short_dynamic", "full_static"})
        self.assertEqual(family["short_dynamic"]["6"]["net"], 1.75)
        self.assertEqual(family["cash"]["6"]["net"], 10)
        self.assertEqual(family["full_static"]["6"]["net"], 7)
        self.assertEqual(result["entry"]["all"]["full"]["mse"], 1.25**2 / 2)
        self.assertAlmostEqual(
            result["entry"]["all"]["full"]["normalized_mse"], 1.25**2 / (2 * 15**2)
        )
        self.assertEqual(result["delayed_entry"]["repeat"]["full"]["realized_gross"], 11.25)

    def test_unavailable_short_account_precludes_joint_inference(self):
        panel, short = calendars()
        affected = short.policy.isin(["full_dynamic", "full_trail"]) & short.date.eq(DAYS[-1])
        short.loc[affected, ["n", "net_cents"]] = pd.NA
        result = audit._portfolios(DAYS, panel, short)
        self.assertFalse(result["primary"]["available"])
        self.assertIsNone(result["primary"]["comparisons"]["cash"]["6"]["simultaneous_lower"])
        self.assertTrue(result["matched"]["available"])

    def test_duplicate_or_missing_controls(self):
        panel, short = calendars()
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, panel, short.iloc[:-1])
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, daily(), short)

    def test_detached_trigger_or_counterfeit_management(self):
        e, p, s = scoring()
        late = p.assign(touch_s=p.touch_s.where(p.touch_s.isna(), p.s + 1795))
        for paths, scores in [
            (p, s.assign(n_long_trail=0)),
            (late, s),
            (p.assign(trail_net=0), s),
            (p.iloc[:-1], s),
        ]:
            with self.assertRaises(ValueError):
                audit._diagnostics(DAYS, e, paths, scores)
        valid = p.assign(touch_s=p.touch_s.where(p.touch_s.isna(), p.s + 960))
        self.assertEqual(audit._diagnostics(DAYS, e, valid, s)["entry"]["all"]["paired"], 2)
