"""Closing-pressure references and public risk reconstruction on synthetic ES marks."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m25_events import (
        COLUMNS,
        GRID,
        PRICES,
        TERMINAL,
        TIMES,
        WHEN,
        events,
        previous,
        verify,
    )

DAY, PRIOR = "2024-04-01", "2024-03-28"


def cash(step=10, change=5):
    t = np.arange(54000, 79210, 3)
    whole = np.clip((t - 55800) // 300, 0, 71)
    ticks = 20000 + step * whole + (t // 3) % 2
    ticks[t >= WHEN] = 20000 + 71 * step + change + (t[t >= WHEN] // 3) % 2
    return np.column_stack((t, ticks / 4))


def prior(mark):
    t = np.arange(75000, 79500, 3)
    ticks = mark - 1 + (t // 3) % 2
    ticks[t >= 79200] += 25
    return np.column_stack((t, ticks / 4))


@unittest.skipUnless(RESEARCH, "research dependencies")
class ClosingPressure(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        (self.data / "m2").mkdir()
        self.file = self.data / "m2" / (PRIOR + ".npy")
        np.save(self.file, prior(20725))
        self.enterContext(patch("quant.m25_events.previous", return_value=PRIOR))
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY, PRIOR}))

    def events(self, raw):
        x = events(DAY, raw, self.data)
        self.assertEqual(x.columns.tolist(), COLUMNS)
        self.assertEqual(sum(x.attrs["counts"][k] for k in TERMINAL), 1)
        self.assertEqual(x.attrs["counts"]["events"], len(x))
        if len(x):
            self.assertTrue(verify(x))
        return x

    def test_two_different_sides_and_exact_tick_risk(self):
        x = self.events(cash())
        row = x.iloc[0]
        self.assertEqual((row.s, row.mark, row.d), (77382, 20715, -1))
        self.assertEqual((row.prev_date, row.prev_s, row.prev_mark), (PRIOR, 79197, 20725))
        self.assertEqual((row.open_s, row.open_mark, row.open_side), (55800, 20000, 1))
        self.assertEqual((row.quality, row.prev_quality), ("unverified", "unverified"))
        np.testing.assert_array_equal(row[TIMES], np.arange(55800, 77101, 300))
        np.testing.assert_array_equal(row[PRICES], 20000 + 10 * np.arange(72))
        self.assertEqual(row.sum_sq, 7100)
        self.assertAlmostEqual(row.sigma_ticks, np.sqrt(600))
        self.assertEqual(row.r, 37)

    def test_zero_signs_survive_for_the_unconditional_control(self):
        np.save(self.file, prior(20000))
        x = self.events(cash(0, 0))
        row = x.iloc[0]
        self.assertEqual((row.r, row.sigma_ticks, row.open_side, row.d), (12, 0, 0, 0))
        self.assertEqual((x.attrs["counts"]["zero_side"], x.attrs["counts"]["zero_open"]), (1, 1))

    def test_published_bar_and_both_snapshot_prefixes(self):
        today = cash()
        past = prior(20725)
        folder = self.data / "m3bars"
        folder.mkdir()

        def save(day, raw, cutoff):
            bars = []
            labels = raw[:, 0] // 60
            for m in np.unique(labels):
                if m >= (cutoff - 2) // 60:
                    continue
                prices = raw[labels == m, 1]
                bars.append([m, prices[0], prices.max(), prices.min(), prices[-1], 100])
            np.save(folder / (day + ".npy"), np.array(bars))

        save(PRIOR, past, 80000)
        save(DAY, today, 80000)
        full = self.events(today)
        self.assertEqual((full.quality.iat[0], full.prev_quality.iat[0]), ("aligned", "aligned"))
        save(PRIOR, past, 79197)
        save(DAY, today, 77382)
        np.save(self.file, past[past[:, 0] < 79200])
        cut = self.events(today[today[:, 0] <= 77382])
        pd.testing.assert_frame_equal(full, cut, check_exact=True)
        self.assertTrue(self.events(today[today[:, 0] < 77382]).empty)

    def test_grid_discontinuity_or_absent_opening_cannot_be_filled_in(self):
        a = cash()
        t = a[:, 0]
        for broken, status in (
            (a[(t <= 60090) | (t >= 60102)], "grid_interrupted"),
            (a[t > 55800], "grid_clock"),
            (a[(t < WHEN) | (t > WHEN + 9)], "entry_clock"),
        ):
            x = self.events(broken)
            self.assertTrue(x.empty)
            self.assertEqual(x.attrs["counts"][status], 1)
        a[(t >= 66000) & (t <= 66186), 1] = 5025.0
        self.assertEqual(self.events(a).attrs["counts"]["grid_interrupted"], 1)

    def test_no_prior_date_fallback_and_stale_reference(self):
        raw = cash()
        self.file.rename(self.file.with_name("2024-03-27.npy"))
        self.assertEqual(self.events(raw).attrs["counts"]["prior_missing"], 1)
        old = prior(20725)
        np.save(self.file, old[old[:, 0] < 79194])
        self.assertEqual(self.events(raw).attrs["counts"]["prior_clock"], 1)
        old[old[:, 0] >= 79161, 1] = 5000
        np.save(self.file, old)
        self.assertEqual(self.events(raw).attrs["counts"]["prior_quality"], 1)
        with patch("quant.m5_quality._full_days", return_value={DAY}):
            self.assertEqual(self.events(raw).attrs["counts"]["prior_calendar"], 1)
        with patch("quant.m5_quality.roll_window", side_effect=lambda d: d == PRIOR):
            self.assertEqual(self.events(raw).attrs["counts"]["prior_roll"], 1)

    def test_grid_and_sides_reject_tampered_evidence(self):
        x = self.events(cash())
        for name, value in (
            ("prev_date", "2024-03-27"),
            ("mark", 21500),
            ("s", 77390),
            ("prev_s", 79200),
            ("open_side", -1),
            ("grid_s_12", GRID[12] + 1),
            ("grid_tick_23", 21120),
            ("sum_sq", 1),
            ("sigma_ticks", np.nan),
            ("r", 36),
            ("quality", "divergent"),
        ):
            with self.assertRaises(ValueError):
                verify(x.assign(**{name: value}))
        with self.assertRaises(ValueError):
            verify(pd.concat([x, x]))


@unittest.skipUnless(RESEARCH and find_spec("exchange_calendars"), "exchange calendars")
class PreviousSession(unittest.TestCase):
    def test_holiday_early_close_and_year_boundary(self):
        self.assertEqual(previous(DAY), PRIOR)
        self.assertEqual(previous("2024-12-02"), "2024-11-29")
        self.assertEqual(previous("2025-01-02"), "2024-12-31")
        with self.assertRaises(ValueError):
            previous("2024-03-29")
