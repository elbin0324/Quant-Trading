"""Synthetic checks for the optional V1 alternate SPY feed."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.output import digest
    from quant.v1_alternate import SNAPSHOTS, _prefixes, alternate_days


@unittest.skipUnless(RESEARCH, "install the research extra")
class AlternateDaysTests(unittest.TestCase):
    def frame(self, stamps):
        # Deliberately supply the columns out of order.
        return pd.DataFrame(
            dict(
                timestamp=stamps,
                close=512.3456,
                high=513.0,
                low=511.0,
                volume=12000.0,
                open=512.0,
            )
        )

    def test_dst_short_days_boundaries_and_missing_dates(self):
        stamps = pd.to_datetime(
            [
                "2025-11-28 14:30Z",  # Short day.
                "2025-12-01 14:29Z",  # Premarket.
                "2025-12-01 14:30Z",
                "2025-12-01 14:32Z",  # After gap.
                "2025-12-01 21:00Z",  # After hours.
                "2025-12-03 14:31Z",  # Missing open.
            ]
        )
        days = _prefixes(self.frame(stamps), "2025-11-28", "2025-12-03")
        self.assertEqual(list(days), ["2025-12-01", "2025-12-02", "2025-12-03"])
        self.assertEqual([row.shape for row in days.values()], [(1, 5), (0, 5), (0, 5)])
        np.testing.assert_array_equal(
            days["2025-12-01"][0], [512.0, 513.0, 511.0, 512.3456, 12000.0]
        )
        summer = self.frame(pd.date_range("2025-06-02 13:29Z", periods=392, freq="min"))
        days = _prefixes(summer, "2025-06-02", "2025-06-02")
        self.assertEqual(days["2025-06-02"].shape, (390, 5))

    def test_both_duplicate_copies_and_invalid_bars_end_the_prefix(self):
        date = "2025-04-23"
        frame = self.frame(pd.date_range(f"{date} 13:30Z", periods=4, freq="min"))
        repeated = frame.iloc[[0, 1, 1, 2, 3]]
        self.assertEqual(len(_prefixes(repeated, date, date)[date]), 1)
        for field, value in [
            ("open", np.nan),
            ("high", 512.0),
            ("low", 0.0),
            ("low", 512.1),
            ("close", np.inf),
            ("volume", 0.0),
            ("volume", 2.5),
        ]:
            with self.subTest(field=field, value=value):
                bad = frame.copy()
                bad.loc[1, field] = value
                self.assertEqual(len(_prefixes(bad, date, date)[date]), 1)

    def test_bad_clock_metadata_rejected(self):
        date = "2025-04-23"
        index = pd.date_range(f"{date} 13:30Z", periods=2, freq="min")
        for stamps in [
            index[::-1],
            index.tz_localize(None),
            index.insert(0, pd.NaT),
            index + pd.Timedelta(microseconds=1),
        ]:
            with self.subTest(stamps=stamps), self.assertRaisesRegex(ValueError, "Expected"):
                _prefixes(self.frame(stamps), date, date)

    def test_reject_other_symbols_or_units_without_parsing(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "alpaca.parquet"
            path.write_bytes(b"unverified SPY archive")
            with self.assertRaisesRegex(ValueError, "raw SPY Alpaca"):
                alternate_days(path)

    @unittest.skipUnless(find_spec("duckdb"), "install the archive extra")
    def test_read_parquet(self):
        import duckdb

        frame = self.frame(pd.date_range("2023-01-03 14:30Z", periods=2, freq="min"))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.parquet"
            duckdb.from_df(frame).write_parquet(str(path))
            with patch.dict(SNAPSHOTS, {"alpaca.parquet": digest(path)}):
                days = alternate_days(path)
        self.assertEqual(len(days), 931)
        self.assertEqual(days["2023-01-03"].shape, (2, 5))
        self.assertEqual(days["2026-09-30"].shape, (0, 5))
