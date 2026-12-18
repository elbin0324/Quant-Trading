"""Synthetic prefixes for the Model 5 entry and training mask."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from quant.m5_quality import assess, roll_window

DAY = "2023-01-03"


def samples(stop=2700, start=0):
    s = np.arange(start, stop + 1)
    return np.column_stack((s, 5000 + 0.25 * (s % 2 == 0), np.zeros((len(s), 4))))


def candles():
    m = np.arange(45)
    p = np.full(len(m), 5000.0)
    return np.column_stack((m, p, p + 1, p - 1, p, 100 + m))


class QualityTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        (self.data / "m3bars").mkdir()

    def source(self, bars):
        np.save(self.data / "m3bars" / f"{DAY}.npy", bars, allow_pickle=False)

    def check(self, a, idx, day=DAY, **kwargs):
        result = assess(day, a, idx, data=self.data, **kwargs)
        self.assertEqual(result.columns.tolist(), ["ok", "quality"])
        self.assertTrue(result.index.equals(pd.RangeIndex(len(idx))))
        self.assertEqual(result.ok.dtype, bool)
        self.assertTrue(result.ok.equals(result.quality.isin(["aligned", "unverified"])))
        return result.quality.tolist()

    def test_empty_duplicates_order_and_missing_source(self):
        self.assertEqual(self.check(np.empty((0, 6)), []), [])
        self.assertEqual(
            self.check(samples(), [1200, 1199, 1200]),
            ["unverified", "warmup", "unverified"],
        )
        for indices in ([-1], [2701], [0.1], [[1]]):
            with self.assertRaises(ValueError):
                self.check(samples(), indices)

    def test_roll_calendar_and_short_sessions(self):
        self.assertFalse(roll_window("2023-12-06"))
        self.assertTrue(roll_window("2023-12-07"))
        self.assertTrue(roll_window("2023-12-13"))
        self.assertFalse(roll_window("2023-12-14"))
        self.assertTrue(roll_window("2024-06-17"))
        self.assertFalse(roll_window("2024-05-13"))
        self.assertEqual(self.check(samples(), [1600], day="2023-12-11"), ["roll"])
        for day in ("2023-07-03", "2023-07-04", "2023-07-08"):
            self.assertEqual(self.check(samples(), [1600], day=day), ["closed"])

    def test_historical_halt_and_resumption(self):
        a = samples(82500, start=78000)
        idx = [2100, 3000, 4199, 4200]
        self.assertEqual(
            self.check(a, idx, day="2021-06-25"), ["closed", "warmup", "warmup", "unverified"]
        )
        self.assertEqual(self.check(a, idx, day="2021-06-28"), ["unverified"] * 4)

    def test_gap_jump_and_flat_feed_restart_warmup(self):
        a = np.delete(samples(), np.arange(1210, 1220), axis=0)
        self.assertEqual(self.check(a, [1210, 2409, 2410]), ["warmup", "warmup", "unverified"])
        a = samples()
        a[1210:, 1] += 30
        self.assertEqual(self.check(a, [1210, 2409, 2410]), ["warmup", "warmup", "unverified"])
        a = samples()
        a[1200:1380, 1] = 5000.25
        a[1380, 1] = 5000
        self.assertEqual(
            self.check(a, [1229, 1230, 1379, 1380, 2579, 2580]),
            ["unverified", "stale", "stale", "warmup", "warmup", "unverified"],
        )

    def test_publication_lag_and_future_invariance(self):
        bars = candles()
        bars[12:20, 1:5] += 2
        self.source(bars)
        a = samples()
        self.assertEqual(self.check(a, [1201, 1202, 2400]), ["aligned", "divergent", "aligned"])
        self.source(bars[:19])
        self.assertEqual(self.check(a[:1202], [1201]), ["aligned"])
        bars[19:, 1:5] += 200
        self.source(bars)
        a[1202:, 1] += 200
        self.assertEqual(self.check(a, [1201, 1202]), ["aligned", "warmup"])

    def test_overlap_and_median_threshold(self):
        bars = candles()
        bars[:, 1:5] += 1.5
        self.source(bars[10:20])
        self.assertEqual(self.check(samples(), [1202]), ["aligned"])
        self.source(bars[11:20])
        self.assertEqual(self.check(samples(), [1202]), ["overlap"])
        self.source(bars[:0])
        self.assertEqual(self.check(samples(), [1202]), ["overlap"])
        self.source(bars[20:])
        self.assertEqual(self.check(samples(), [1202]), ["overlap"])

    def test_seconds_are_end_stamped_and_snapshots_are_not(self):
        self.source(candles())
        a = samples()
        a[::60, 1] = 5002
        self.assertEqual(self.check(a, [1202]), ["aligned"])
        self.assertEqual(self.check(a[1:], [1201], seconds=True), ["divergent"])

    def test_older_than_six_seconds_cannot_match(self):
        self.source(candles())
        a = samples()
        # Six missing closes leave just nine pairs, without triggering a >10s reset.
        drop = np.ravel(60 * np.arange(6, 12)[:, None] - np.arange(1, 7))
        a = np.delete(a, drop, axis=0)
        self.assertEqual(self.check(a, [np.searchsorted(a[:, 0], 1202)]), ["overlap"])

    def test_invalid_prefix(self):
        for column, value in ((0, 3.25), (0, 1), (1, 4999.8), (1, np.nan)):
            a = samples()
            a[10, column] = value
            with self.assertRaises(ValueError):
                self.check(a, [1500])
