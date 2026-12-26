"""Exact frozen sweep and response checks on synthetic recordings only."""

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

    from quant import m21_clock, m23_clock
    from quant.m21_paths import paths

DAY = "2026-03-10"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ResponseTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        for sub in ("m3_second", "m2"):
            (self.data / sub).mkdir()
        sweep = np.array([55800, 55920, 57600, 57720])
        outward = np.array([1, -1, 1, -1])
        side = np.array([1, 1, -1, -1])
        self.events = pd.DataFrame(
            dict(
                date=DAY,
                s=sweep + 60,
                kind=["pre", "pre", "open", "open"],
                d=outward,
                rule=side,
                level_tick=24000,
                band=2,
                r=12,
                sweep_s=sweep,
                sweep_mark=24000 + 2 * outward,
                mark=24000 + 2 * side,
            )
        )
        self.scores = (
            self.events[["date", "s"]].assign(full_side=side, base_side=[0, 1, -1, 0]).iloc[::-1]
        )
        t = np.arange(55710, 59601)
        price = 6000.0 + (t % 2) / 4
        price[t.searchsorted(sweep)] += outward / 2
        price[t.searchsorted(sweep + 60)] += side / 2
        coarse = np.column_stack((t, price, price, price, price))[::3]
        np.save(self.data / f"m2/{DAY}.npy", coarse)
        self.paths = paths(DAY, coarse, self.events, horizon=1800).iloc[::-1]
        price[t.searchsorted(sweep[1])] = 5999.75
        price[t.searchsorted(sweep[1] + 60)] = 6000.25
        price[t.searchsorted(sweep[2] + 60)] = 6000.50
        self.fine = np.column_stack((t, price, np.ones(len(t)), price, np.ones(len(t))))
        self.dates = {}
        self.enterContext(patch.object(m21_clock, "_calendar", return_value=self.dates))

    def audit(self, missing=()):
        tape = self.fine[~np.isin(self.fine[:, 0], missing)]
        self.dates[DAY] = ("pilot", len(tape))
        np.save(self.data / f"m3_second/{DAY}.npy", tape)
        report = m23_clock.audit(self.events, self.scores, self.paths, self.data)
        return json.loads(json.dumps(report, allow_nan=False))

    def test_corroboration_requires_both_exact_marks(self):
        report = self.audit(missing=[57780])
        m23_clock.verify(report, self.events, self.scores, self.paths)
        counts = report["confirmation"]["all"]
        self.assertEqual(
            (counts["contacts"], counts["sweep_observed"], counts["sweep_reached"]), (4, 4, 3)
        )
        self.assertEqual(counts["decision"], dict(observed=3, same=1, neutral=1, opposite=1))
        self.assertEqual(counts["both_observed"], 3)
        self.assertEqual(
            counts["decision_after_matched_sweep"], dict(observed=2, same=1, neutral=0, opposite=1)
        )
        self.assertEqual(report["contacts"][2]["check"]["response_side"], 1)
        self.assertEqual(report["contacts"][2]["full_side"], -1)
        self.assertEqual(report["model"]["all"]["selected_side"]["matched"], 2)
        self.assertEqual(report["summary"]["all"]["selected_side"]["matched"], 3)
        self.assertEqual(report["confirmation"]["follow"]["contacts"], 2)
        self.assertEqual(report["confirmation"]["fade"]["contacts"], 2)
        self.assertEqual(report["confirmation"]["pre"]["decision"]["same"], 1)
        self.assertEqual(report["confirmation"]["open"]["decision"]["opposite"], 1)

    def test_missing_sweep_does_not_remove_or_reclassify_a_decision(self):
        report = self.audit(missing=[55800])
        counts = report["confirmation"]["all"]
        self.assertEqual(counts["decision"]["observed"], 4)
        self.assertEqual(counts["sweep_observed"], 3)
        self.assertIsNone(report["contacts"][0]["check"]["sweep_reached"])
        self.assertEqual(report["summary"]["all"]["selected_side"]["matched"], 4)
        self.assertEqual(counts["decision_after_matched_sweep"]["same"], 1)

    def test_reject_mismatched_rule_clocks_or_snapshots(self):
        for changes in (
            dict(band=3),
            dict(sweep_s=self.events.s - 70),
            dict(rule=-self.events.rule),
            dict(sweep_mark=self.events.sweep_mark + self.events.d),
        ):
            with (
                self.subTest(keys=list(changes)),
                patch.object(self, "events", self.events.assign(**changes)),
                self.assertRaises(ValueError),
            ):
                self.audit()
        with (
            patch.object(self, "scores", self.scores.assign(base_side=-self.scores.full_side)),
            self.assertRaises(ValueError),
        ):
            self.audit()

    def test_verify_recomputes_responses_and_model_subset(self):
        report = self.audit()
        report["contacts"][0]["check"]["response_side"] = 0
        with self.assertRaises(ValueError):
            m23_clock.verify(report, self.events, self.scores, self.paths)
        report["contacts"][0]["check"]["response_side"] = 1
        report["model"]["all"]["selected_side"]["matched"] += 1
        with self.assertRaises(ValueError):
            m23_clock.verify(report, self.events, self.scores, self.paths)
