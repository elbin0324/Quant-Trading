"""Price discrepancy persistence, gaps and relaxed run accounting."""

import csv
import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from quant.m18_persistence import END, blocks, profile, study, unpack
from tools.m18_persistence import HEADER, differences, run

DAY = "2026-03-25"


class Persistence(unittest.TestCase):
    def test_zero_based_age_and_best_post_delay_tick_per_run(self):
        marks = dict(enumerate([20, 1, 3, 1, 1, 1, 3, 4] + [-1] * 7 + [0], start=1))
        d = profile(DAY, marks)
        self.assertEqual((d["runs"], d["max_age"], d["nonzero"]), (2, 7, 15))
        self.assertEqual(d["strict"]["0"]["gross"], 26.25)
        six = d["strict"]["6"]
        self.assertEqual((six["eligible"], six["gross"]), (2, 6.25))
        self.assertEqual(six["fees"]["3.72"], dict(positive=1, surplus=1.28, dates=1, in_band=1))
        self.assertEqual(six["fees"]["1.22"]["surplus"], 3.81)
        self.assertEqual(six["fees"]["6.22"]["positive"], 0)
        self.assertEqual(d["lookahead"]["6"]["persistent"], 3)
        self.assertEqual(d["strict"]["12"]["eligible"], 0)
        self.assertEqual(d["strict"]["0"], d["endpoints"]["0"])

    def test_intervening_gaps_and_resets_use_one_per_fill_run(self):
        marks = dict(enumerate([1, 1, 0, 0, 0, 0, 3, 5], start=1))
        marks.update({20: -1, 26: -3, 40: -2, 46: None, 50: -2, 56: 1, END: 1})
        d = profile(DAY, marks)
        self.assertEqual(d["strict"]["6"]["eligible"], 0)
        self.assertEqual(d["endpoints"]["6"]["eligible"], 2)
        self.assertEqual(d["endpoints"]["6"]["gross"], 10)
        self.assertEqual(d["endpoints"]["6"]["fees"]["3.72"]["surplus"], 2.56)
        labels = d["lookahead"]["6"]
        self.assertEqual(labels["reset"], 2)
        self.assertEqual(labels["interrupted"], 1)
        self.assertEqual(labels["other"], 1)
        self.assertEqual(labels["no_mes"], 1)
        self.assertEqual(labels["outside"], 1)
        self.assertEqual(sum(labels.values()), d["nonzero"])

    def test_sessions_do_not_join_and_partial_dates_remain(self):
        first = {i: 3 for i in range(END - 5, END + 1)}
        second = {i: 3 for i in range(1, 7)}
        days = {DAY: first, "2026-03-26": second, "2026-03-27": {1: None, 2: 0, 3: 0, 6: 0}}
        report = study(days)
        a = report["all"]
        self.assertEqual((a["es"], a["paired"], a["gaps"], a["missing_between"]), (16, 15, 1, 2))
        self.assertEqual((a["max_age"], a["runs"], a["strict"]["6"]["eligible"]), (5, 2, 0))
        self.assertEqual(a["strict"]["0"]["fees"]["3.72"]["surplus"], 0.06)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with gzip.open(root / "persistence.csv.gz", "wt", newline="") as f:
                w = csv.writer(f)
                w.writerow(HEADER)
                for day, marks in days.items():
                    w.writerows(blocks(day, marks))
            self.assertEqual(run(root), report)
            self.assertEqual(json.loads((root / "persistence.json").read_text()), report)

    def test_corrupt_series_and_overlapping_blocks(self):
        for bad in ({}, {1: 1.5}, {0: 1}, {END + 1: 0}):
            with self.assertRaises(ValueError):
                profile(DAY, bad)
        with self.assertRaises(ValueError):
            study({})
        for next_start in (1, 2, 3):
            with self.assertRaises(ValueError):
                unpack([(DAY, 1, "2 x"), (DAY, next_start, "3")])

    @unittest.skipUnless(find_spec("numpy"), "raw conversion requires NumPy")
    def test_partial_close_conversion_and_price_grid(self):
        import numpy as np

        rows = np.array(
            [[1, 100.25, 2, 100, 1], [2, 101, 1, np.nan, np.nan], [4, 100.5, 1, 101, 1]]
        )
        self.assertEqual(differences(rows), {1: 1, 2: None, 4: -2})
        with self.assertRaises(ValueError):
            differences(rows[::-1])
        rows[0, 1] += 0.01
        with self.assertRaises(ValueError):
            differences(rows)
