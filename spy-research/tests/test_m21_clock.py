"""V21 fixed-decision sensitivity. All price histories below are synthetic."""

import json
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_clock as clock
    from quant.m21_paths import paths

DAY = "2026-03-10"
OTHER = "2023-12-04"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ClockTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        for sub in ("m3_second", "m18_ticks/tbbo", "m2"):
            (self.data / sub).mkdir(parents=True)
        self.file = self.data / f"m3_second/{DAY}.npy"
        self.original = self.data / f"m2/{DAY}.npy"
        t = np.arange(3000, 3601)
        p = 6000.0 + (t % 2) / 4
        fine = np.column_stack((t, p, np.ones(len(t)), p, np.ones(len(t))))
        # A different initial mark. The stop is visible between snapshot times.
        fine[0, 1] = 6000.25
        fine[7, 1] = 5997
        fine[13, 1] = 5999.75
        fine[13, 3] = 6000
        self.fine = np.delete(fine, 3, axis=0)
        np.save(self.file, self.fine)
        tbbo = self.fine[:5].copy()
        tbbo[:, 3:] = np.nan
        np.save(self.data / f"m18_ticks/tbbo/{OTHER}.npy", tbbo)
        self.dates = {DAY: ("pilot", len(self.fine)), OTHER: ("tbbo", len(tbbo))}
        self.enterContext(patch.object(clock, "_calendar", return_value=self.dates))
        t = np.arange(2997, 3601, 3)
        p = 6000.0 + (t % 2) / 4
        coarse = np.column_stack((t, p, p, p, p))
        np.save(self.original, coarse)
        self.events = pd.DataFrame(
            dict(date=DAY, s=t[:4], d=[1, -1, 1, -1], mark=(4 * p[:4]).astype(int), r=12)
        )
        self.scores = self.events[["date", "s"]].assign(full_side=[-1, 1, 0, 0]).iloc[::-1]
        self.paths = paths(DAY, coarse, self.events).iloc[::-1]

    def audit(self):
        return clock.audit(self.events, self.scores, self.paths, data=self.data)

    def test_exact_clocks_and_same_feed_thinning(self):
        report = json.loads(json.dumps(self.audit(), allow_nan=False))
        clock.verify(report, self.events, self.scores, self.paths)
        rows = report["contacts"]
        self.assertEqual([r["support"] for r in rows], ["outside", "matched", "absent", "matched"])
        self.assertEqual(rows[1]["decision_delta_ticks"], 1)
        case = rows[1]["paths"][2]
        self.assertEqual((case["side"], case["delay"]), (1, 6))
        self.assertEqual(case["full"]["lag_ticks"], -1)
        self.assertEqual(case["thin"]["lag_ticks"], -1)
        self.assertEqual(case["original"]["lag_ticks"], 0)
        for ref in ("original", "thin"):
            self.assertEqual(case[ref]["static"]["reason"], "time")
        leg = case["full"]["static"]
        self.assertEqual((leg["trigger_s"], leg["exit_s"], leg["reason"]), (3007, 3013, "stop"))
        self.assertEqual((leg["gross_ticks"], leg["mes_delta_ticks"]), (-1, 1))
        self.assertEqual(rows[1]["paths"][0]["full"]["touch_s"], 3007)
        self.assertIsNone(rows[1]["paths"][0]["thin"]["touch_s"])
        totals = report["summary"]["all"]
        self.assertEqual((totals["dates"], totals["dates_with_coarse"]), (2, 1))
        self.assertEqual(totals["common_seconds"], 200)
        self.assertEqual(totals["equal_prices"], 199)
        self.assertEqual(report["summary"]["tbbo"]["both_sides"]["contacts"], 0)
        both, selected = totals["both_sides"], totals["selected_side"]
        self.assertEqual((both["contacts"], both["matched"]), (4, 2))
        self.assertEqual((selected["contacts"], selected["matched"]), (2, 1))
        all6 = both["by_delay"]["6"]["static"]["full_minus_thin"]
        self.assertEqual((all6["paths"], all6["paired"], all6["unpriced"]), (4, 2, 2))
        self.assertEqual(all6["management_time_changed"], 1)
        summary = selected["by_delay"]["6"]["static"]
        for ref in ("full_minus_original", "full_minus_thin"):
            self.assertEqual(summary[ref]["paths"], 1)
            self.assertEqual(summary[ref]["delta_ticks"], -1)
            self.assertEqual(summary[ref]["reason_changed"], 1)
        self.assertEqual(summary["full_minus_thin"]["lag_delta_ticks"], 0)
        self.assertEqual(summary["full_minus_original"]["lag_delta_ticks"], -1)
        self.assertEqual(summary["mes_minus_es"]["delta_ticks"], 1)
        self.assertEqual(selected["by_delay"]["12"]["static"]["full_minus_thin"]["delta_ticks"], 0)

    def test_missing_exact_mes_endpoint_is_not_carried(self):
        for s in (3006, 3013):
            fine = self.fine.copy()
            fine[fine[:, 0] == s, 3:] = np.nan
            np.save(self.file, fine)
            selected = self.audit()["summary"]["pilot"]["selected_side"]
            mes = selected["by_delay"]["6"]["static"]["mes_minus_es"]
            self.assertEqual((mes["pilot_clean"], mes["paired"]), (1, 0))
            self.assertIsNone(mes["delta_ticks"])

    def test_longer_horizon_preserves_clocks_and_changes_time_limit(self):
        # Both tapes extend beyond the original deadline. A later jump only
        # appears between snapshots in the longer study.
        t = np.arange(3601, 4807)
        p = 6000.0 + (t % 2) / 4
        extra = np.column_stack((t, p, np.ones(len(t)), p, np.ones(len(t))))
        extra[102, 1] = 6006
        np.save(self.file, np.vstack([self.fine, extra]))
        self.dates[DAY] = ("pilot", len(self.fine) + len(extra))
        coarse = np.vstack([np.load(self.original), np.column_stack((t, p, p, p, p))[2::3]])
        np.save(self.original, coarse)
        self.paths = paths(DAY, coarse, self.events)
        short = self.audit()
        self.assertNotIn("horizon_s", short)
        self.assertEqual(short["contacts"][1]["paths"][3]["full"]["static"]["exit_s"], 3600)
        self.paths = paths(DAY, coarse, self.events, horizon=1800)
        long = clock.audit(self.events, self.scores, self.paths, data=self.data, horizon=1800)
        self.assertEqual(long["horizon_s"], 1800)
        for a, b in zip(short["contacts"], long["contacts"], strict=True):
            self.assertEqual(
                {k: v for k, v in a.items() if k != "paths"},
                {k: v for k, v in b.items() if k != "paths"},
            )
        leg = long["contacts"][1]["paths"][3]
        self.assertEqual(leg["full"]["static"]["trigger_s"], 3703)
        self.assertEqual(leg["thin"]["static"]["exit_s"], 4800)
        self.assertEqual(leg["original"]["static"]["exit_s"], 4800)
        with self.assertRaises(ValueError):
            clock.verify(long, self.events, self.scores, self.paths)
        for duration in (0, 900, 1800.0, False):
            with self.subTest(horizon=duration), self.assertRaises(ValueError):
                clock.audit(self.events, self.scores, self.paths, data=self.data, horizon=duration)

    def test_partial_tapes_and_gaps(self):
        for predicate, expected in (
            (self.fine[:, 0] <= 3005, "unpriced"),
            ((self.fine[:, 0] == 3000) | (self.fine[:, 0] >= 3030), "interrupted_priced"),
        ):
            with self.subTest(expected=expected):
                np.save(self.file, self.fine[predicate])
                self.dates[DAY] = ("pilot", int(predicate.sum()))
                selected = self.audit()["summary"]["all"]["selected_side"]
                summary = selected["by_delay"]["6"]["trail"]
                for ref in ("full_minus_original", "full_minus_thin"):
                    self.assertEqual(summary[ref][expected], 1)
                    self.assertEqual(summary[ref]["paired"], 0)
                    self.assertIsNone(summary[ref]["sum_abs_ticks"])
                self.assertEqual(summary["mes_minus_es"]["pilot_clean"], 0)

    def test_reject_changed_or_duplicated_evidence(self):
        report = self.audit()
        for key, value in (
            ("s", 3001),
            ("full_side", -1),
            ("paths", []),
            ("decision_delta_ticks", None),
        ):
            altered = deepcopy(report)
            altered["contacts"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                clock.verify(altered, self.events, self.scores, self.paths)
        for name in ("original", "thin", "full"):
            altered = deepcopy(report)
            altered["contacts"][1]["paths"][0][name]["entry_s"] = 3001
            altered["summary"] = clock.summarize(altered)
            with self.subTest(name=name), self.assertRaises(ValueError):
                clock.verify(altered, self.events, self.scores, self.paths)
        altered = deepcopy(report)
        altered["contacts"][1]["paths"][2]["thin"]["lag_ticks"] += 1
        altered["summary"] = clock.summarize(altered)
        with self.assertRaisesRegex(ValueError, "inconsistent ES marks"):
            clock.verify(altered, self.events, self.scores, self.paths)
        report["summary"]["all"]["es_seconds"] += 1
        with self.assertRaises(ValueError):
            clock.verify(report, self.events, self.scores, self.paths)

    def test_input_alignment_required_before_any_repricing(self):
        for key, bad in (
            ("events", self.events.assign(mark=24002)),
            ("scores", self.scores.iloc[1:]),
            ("scores", self.scores.assign(full_side=2)),
            ("paths", self.paths.assign(side=1)),
            ("paths", self.paths.assign(delay=self.paths.delay + 1)),
            ("paths", self.paths.assign(entry_gap=np.nan)),
        ):
            with self.subTest(key=key), patch.object(self, key, bad), self.assertRaises(ValueError):
                self.audit()

    def test_invalid_tape_fails_closed(self):
        for column, value in ((0, 3000), (0, 3001.5), (1, 6000.125), (2, 0), (3, np.nan), (4, 1.2)):
            fine = self.fine.copy()
            fine[1, column] = value
            np.save(self.file, fine)
            with self.subTest(column=column), self.assertRaises(ValueError):
                self.audit()
        np.save(self.file, self.fine[:-1])
        with self.assertRaises(ValueError):
            self.audit()
        np.save(self.file, np.vstack([self.fine, [82800, 6000, 1, 6000, 1]]))
        self.assertEqual(self.audit()["summary"]["pilot"]["es_seconds"], len(self.fine))
        np.save(self.data / f"m18_ticks/tbbo/{OTHER}.npy", self.fine[:5])
        with self.assertRaises(ValueError):
            self.audit()
