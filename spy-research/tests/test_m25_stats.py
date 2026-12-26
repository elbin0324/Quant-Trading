"""One daily appointment. Artificial prices, tie abstentions and protective stops."""

import json
import unittest
from unittest.mock import patch

from tests.test_m21_stats import DAYS, HAS_RESEARCH, daily

if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m25_stats as audit


def proposals():
    rows, prices, signals = [], [], []
    for i, (d, op) in enumerate(((1, -1), (-1, -1), (0, 1))):
        key = dict(date=DAYS[1 + i], s=77380 + i)
        rows.append(
            dict(
                **key,
                d=d,
                open_side=op,
                r=12,
                mark=24000,
                prev_mark=24000 - d,
                open_mark=24000 - op,
            )
        )
        signals.append(dict(**key, full_side=d, base_side=op, **dict.fromkeys(audit.FLAGS, 1)))
        for lag, cost in audit.COST.items():
            for sign in (-1, 1):
                stop = sign == -1 and i == 1
                gross = -1500 if stop else sign * 1250
                prices.append(
                    dict(
                        **key,
                        delay=lag,
                        side=sign,
                        entry=24002,
                        entry_s=key["s"] + lag,
                        endpoint=24012,
                        endpoint_s=key["s"] + 1801,
                        static_reason="stop" if stop else "time",
                        static_gross=gross,
                        static_net=gross - cost,
                        trail_gross=gross - 125,
                        trail_net=gross - 125 - cost,
                    )
                )
    return (pd.DataFrame(x) for x in (rows, prices, signals))


def portfolios():
    original = daily()
    original["n"] = original.date.isin(DAYS[1:4]).astype("Int64")
    original["contracts"] = original.n.copy()
    original["cost_cents"] = original.contracts * original.scenario.map(audit.COST)
    original["gross_cents"] = original.n * np.where(original.date.eq(DAYS[1]), -500, 1250)
    original["net_cents"] = original.gross_cents - original.cost_cents
    matched = original.matched_dynamic_cents.notna()
    original.loc[matched, "matched_dynamic_cents"] = (
        original.net_cents[matched] - original.n[matched] * 125
    )
    long = original.copy()
    timed = long.policy.eq("full_static") & long.date.eq(DAYS[2])
    long.loc[timed, ["net_cents", "gross_cents"]] -= 250
    return original, long


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ClosingComparisons(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_stop_lag_and_tie(self):
        events, prices, scores = proposals()
        report = audit.stats(DAYS, *portfolios(), events, prices.iloc[::-1], scores)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["seed"], 25025)
        self.assertEqual(report["slots"], 3)
        r = report["economics"]["6"]["all"]
        self.assertEqual(r["previous"]["active"], 2)
        self.assertEqual(r["previous"]["ties"], 1)
        self.assertEqual(r["previous"]["stops"], 1)
        self.assertEqual(r["long"]["active"], 3)
        self.assertEqual(r["joint"]["paired"], 3)
        self.assertEqual(r["joint"]["disagreements"], 2)
        self.assertAlmostEqual(r["previous"]["gross"], -1.25)
        self.assertAlmostEqual(r["previous"]["net"], -1.25 - 3.72)
        self.assertAlmostEqual(r["previous"]["timed_minus_trail"], 1.25)
        self.assertAlmostEqual(r["joint"]["previous_net"], (-2.5 - 2 * 3.72) / 3)
        self.assertAlmostEqual(r["joint"]["previous_minus_open"], (25 - 12.5 + 3.72) / 3)
        z = r["previous"]["uninterrupted"]
        self.assertEqual(z["n"], 2)
        self.assertAlmostEqual(z["fill_to_end"], 0)
        self.assertAlmostEqual(z["stop_effect"], -1.25)
        b = r["long"]["uninterrupted"]
        self.assertEqual(b["decision_to_end"], 15)
        self.assertEqual(b["decision_to_fill"], 2.5)
        self.assertEqual(b["fill_to_end"], 12.5)

    def test_denominator_and_controls(self):
        report = audit.stats(DAYS, *portfolios(), *proposals())
        family = report["primary"]["comparisons"]
        self.assertEqual(set(family), {"cash", "base_static", "long_static", "full_dynamic"})
        self.assertEqual(family["long_static"]["6"]["net"], 2.5)
        self.assertEqual(report["matched"]["comparisons"]["full_static"]["6"]["net"], -3.75)
        row = report["books"]["full_static"]["6"]
        self.assertEqual(row["n"], 3)
        self.assertAlmostEqual(row["mean_entries"], 0.6)
        self.assertEqual(row["slot_fraction"], 1)
        self.assertFalse(row["cadence"])
        self.assertEqual(row["gross"], 20)
        self.assertAlmostEqual(row["fees"], 11.16)
        self.assertNotIn("full_trail", report["books"])

    def test_gap_keeps_conditional_settlement(self):
        events, p, s = proposals()
        mask = p.date.eq(DAYS[1])
        p.loc[mask, ["endpoint", "endpoint_s"]] = np.nan
        p.loc[mask, "static_reason"] = "gap"
        report = audit.stats(DAYS, *portfolios(), events, p, s)
        r = report["economics"]["6"]["all"]["previous"]
        self.assertEqual(r["priced"], 2)
        self.assertEqual(r["uninterrupted"]["n"], 1)
        self.assertEqual(r["gaps"], 1)

    def test_unpriced_long_account_blocks_shared_bands(self):
        primary, long = portfolios()
        mask = long.policy.eq("full_static") & long.scenario.eq(12) & long.date.ge(DAYS[3])
        long.loc[mask, ["n", "net_cents", "matched_dynamic_cents"]] = pd.NA
        report = audit.stats(DAYS, primary, long, *proposals())
        self.assertFalse(report["primary"]["available"])
        self.assertIsNone(report["primary"]["comparisons"]["cash"]["6"]["simultaneous_lower"])
        self.assertIsNone(report["books"]["long_static"]["12"]["fees"])
        self.assertTrue(report["matched"]["available"])

    def test_anchor_clock_and_unpaired_marks(self):
        e, p, s = proposals()
        for events, scores in [
            (e.assign(d=1), s),
            (e.assign(mark=0), s),
            (e, s.assign(base_side=1)),
            (e, s.assign(z_long_trail=0)),
        ]:
            with self.assertRaises(ValueError):
                audit._signals(DAYS, events, scores)
        x = audit._signals(DAYS, e, s)
        for paths in (
            p.iloc[1:],
            p.assign(endpoint=24013),
            p.assign(entry_s=77380),
            p.assign(static_reason="target"),
        ):
            with self.assertRaises(ValueError):
                audit._align(x, paths)
        d, long = portfolios()
        d.loc[d.date.eq(DAYS[1]), "n"] = 2
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, d, long, e.date)
