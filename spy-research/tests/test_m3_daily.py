import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np

from quant.m3_daily import past


class DailyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        (self.data / "m3bars").mkdir()

    def save(self, day, price):
        rows = [
            [0, price, price + 3, price - 1, price + 1, 1],
            [1120, price, price + 1, price - 2, price, 3],
        ]
        np.save(self.data / "m3bars" / f"{day}.npy", np.array(rows, dtype=float))

    def values(self, day):
        return {k: v for k, v, _ in past(self.data, str(day))}

    def test_prior_week_excludes_target_week_across_year_end(self):
        self.save("2023-12-26", 110)
        self.save("2023-12-29", 100)
        self.save("2024-01-02", 120)
        self.save("2024-01-03", 90)
        self.save("2024-01-04", 500)
        self.assertEqual(past(self.data, "2023-12-26"), ())
        self.assertEqual(
            past(self.data, "2024-01-03"),
            (
                ("prior_day_high", 123, 5),
                ("prior_day_low", 118, 5),
                ("prior_day_close", 120, 5),
                ("prior_week_high", 113, 5),
                ("prior_week_low", 98, 5),
            ),
        )
        self.assertEqual(self.values("2024-01-02")["prior_day_close"], 100)

    def test_age_limit_and_no_substitution_for_missing_week(self):
        self.save("2024-01-05", 100)
        self.save("2024-01-15", 101)
        self.assertTrue(past(self.data, "2024-01-10"))
        self.assertEqual(past(self.data, "2024-01-11"), ())
        self.assertEqual(past(self.data, "2024-01-15"), ())
        self.assertNotIn("prior_week_high", self.values("2024-01-16"))

    def test_all_periods_warm_up_and_update_only_on_completed_closes(self):
        days = [date(2024, 1, 1) + timedelta(days=7 * (i // 5) + i % 5) for i in range(202)]
        for i, day in enumerate(days):
            self.save(day, 100 + i * i)
        for n in (9, 20, 21, 50, 100, 200):
            ema, sma = f"ema_{n}_day", f"sma_{n}_day"
            self.assertNotIn(ema, self.values(days[n - 1]))
            self.assertNotIn(sma, self.values(days[n - 1]))
            mean = sum(100 + i * i for i in range(n)) / n
            self.assertIn((ema, mean, 2), past(self.data, str(days[n])))
            self.assertIn((sma, mean, 2), past(self.data, str(days[n])))
            updated = self.values(days[n + 1])
            self.assertAlmostEqual(updated[ema], mean + 2 * (100 + n * n - mean) / (n + 1))
            self.assertAlmostEqual(updated[sma], mean + n)

    def test_archive_cache_is_per_directory(self):
        self.save("2024-01-08", 100)
        other = self.data / "other"
        (other / "m3bars").mkdir(parents=True)
        with patch("quant.m3_daily.np.load", wraps=np.load) as load:
            self.assertEqual(self.values("2024-01-09"), self.values("2024-01-10"))
            self.assertEqual(load.call_count, 1)
            self.assertEqual(past(other, "2024-01-09"), ())
