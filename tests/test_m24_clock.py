"""Synthetic V24 clock changes around one fixed outward sweep."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_clock, m24_clock
    from quant.m21_paths import paths

DAY = "2026-03-10"
S = 55800


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SweepClockTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        for sub in ("m2", "m3_second"):
            (self.data / sub).mkdir()
        self.dates = {}
        self.enterContext(patch.object(m21_clock, "_calendar", return_value=self.dates))
        t = np.arange(S, S + 1801)
        p = 6000.0 + (t % 2) / 4
        self.coarse = np.column_stack((t, p, p, p, p))[::3]
        np.save(self.data / f"m2/{DAY}.npy", self.coarse)
        self.fine = np.column_stack((t, p, np.ones(len(t)), p, np.ones(len(t))))

    def audit(self, d=1):
        np.save(self.data / f"m3_second/{DAY}.npy", self.fine)
        self.dates[DAY] = ("pilot", len(self.fine))
        self.events = pd.DataFrame(
            [dict(date=DAY, s=S, d=d, mark=24000, level_tick=24000 - 2 * d, band=2, r=12)]
        )
        self.scores = self.events[["date", "s"]].assign(full_side=d, base_side=0)
        self.paths = paths(DAY, self.coarse, self.events, horizon=1800)
        report = m24_clock.audit(self.events, self.scores, self.paths, self.data)
        result = json.loads(json.dumps(report, allow_nan=False))
        m24_clock.verify(result, self.events, self.scores, self.paths)
        return result

    def test_review_eligibility_changes_on_binding_stop_before_or_at_review(self):
        for lag in (59, 60):
            with self.subTest(lag=lag):
                self.fine[59:61, 1] = 6000
                self.fine[lag, 1] = 5997
                report = self.audit()
                for delay in ("6", "12"):
                    result = report["review"][delay]["original"]
                    self.assertEqual(result["reference_only_eligible"], 1)
                    self.assertEqual(result["both_observed"], 1)
                    self.assertIsNone(result["delta_ticks"])
                    thin = report["review"][delay]["thin"]
                    self.assertEqual(thin["reference_only_eligible"], int(lag == 59))

    def test_missed_breach_preserves_side_and_reprices_review(self):
        for d in (1, -1):
            with self.subTest(side=d):
                self.fine[0, 1] = 6000 - d / 4
                self.fine[6, 1] = 6000 + d / 4
                report = self.audit(d)
                self.assertEqual(report["breach"], dict(contacts=1, matched=1, reached=0))
                self.assertEqual(report["contacts"][0]["full_side"], d)
                self.assertEqual(report["review"]["6"]["original"]["delta_ticks"], -1)
                self.assertEqual(report["review"]["12"]["original"]["delta_ticks"], 0)
                self.assertEqual(report["review"]["6"]["thin"]["delta_ticks"], 0)

    def test_late_review_missing_review_and_missing_breach(self):
        original = self.fine
        self.fine = np.delete(original, 60, axis=0)
        report = self.audit()
        self.assertEqual(report["review"]["6"]["original"]["time_changed"], 1)
        self.assertEqual(report["contacts"][0]["reviews"]["full"]["at"], S + 61)
        self.assertEqual(report["contacts"][0]["reviews"]["thin"]["at"], S + 63)
        self.fine = original[:60]
        report = self.audit()
        self.assertIsNone(report["contacts"][0]["reviews"]["full"])
        self.assertEqual(report["review"]["6"]["original"]["reference_only_eligible"], 1)
        self.fine = original[1:]
        report = self.audit()
        self.assertEqual(report["breach"]["matched"], 0)
        self.assertNotIn("reviews", report["contacts"][0])

    def test_gap_before_review_blocks_it_but_later_gap_preserves_it(self):
        original = self.fine
        for start in (25, 61):
            with self.subTest(start=start):
                self.fine = np.delete(original, np.arange(start, start + 15), axis=0)
                report = self.audit()
                self.assertEqual(
                    report["review"]["6"]["original"]["both_eligible"], int(start == 61)
                )
                self.assertEqual(report["review"]["6"]["original"]["both_observed"], 1)

    def test_no_fabricated_clock_or_reversed_decision(self):
        report = self.audit()
        report["contacts"][0]["reviews"]["full"]["at"] = S + 59
        with self.assertRaises(ValueError):
            m24_clock.verify(report, self.events, self.scores, self.paths)
        with self.assertRaises(ValueError):
            m24_clock.audit(self.events, self.scores.assign(full_side=-1), self.paths, self.data)
