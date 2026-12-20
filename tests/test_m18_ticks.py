"""No market files. Exercise clock conventions and V18 private tape validation."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m18_ticks as ticks


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class TickTests(unittest.TestCase):
    def test_nanosecond_boundaries_ties_omission_and_no_carry(self):
        n = ticks.NS
        stamps = np.array([n, 2 * n - 1, 2 * n - 1, 2 * n, 2 * n + 1, 2 * n + 3, 5 * n])
        prices = np.array([101, 101.25, 101.5, 102, 101, 102, 103])
        size = np.arange(1, 8)
        bad = np.array([False] * 4 + [True] + [False] * 2)
        rows, info = ticks.collapse(stamps, prices, size, bad)
        self.assertEqual(rows.utc.tolist(), [1, 5])
        self.assertEqual(rows.price.tolist(), [101.5, 103])
        self.assertEqual(rows.volume.tolist(), [6, 7])
        self.assertEqual(
            info,
            dict(trades=7, invalid_records=1, invalid_seconds=1, discarded_trades=3, seconds=3),
        )
        clean = ticks.collapse(stamps, prices, size, np.zeros(7, bool))[0]
        self.assertEqual(clean.utc.tolist(), [1, 2, 5])
        self.assertEqual(clean.volume.tolist(), [6, 15, 7])

    def test_invalid_trade_or_order(self):
        for stamp, price, size in (
            ([2, 1], [100, 101], [1, 1]),
            ([1, 2], [100, 100.1], [1, 1]),
            ([1, 2], [100, 100.25], [0, 1]),
            ([1, 2], [100, 100.25], [1, np.nan]),
        ):
            with self.assertRaises(ValueError):
                ticks.collapse(np.array(stamp), np.array(price), np.array(size), np.zeros(2, bool))

    def test_session_end_and_dst(self):
        rows = pd.DataFrame(
            dict(
                utc=[
                    int(pd.Timestamp(s).timestamp())
                    for s in (
                        "2023-12-03T23:00:00Z",
                        "2023-12-04T14:30:00Z",
                        "2023-12-04T21:59:59Z",
                        "2026-06-30T22:00:00Z",
                        "2026-07-01T13:30:00Z",
                        "2026-07-01T20:59:59Z",
                    )
                ],
                price=100,
                volume=1,
            )
        )
        days = dict(ticks.sessionize(rows))
        self.assertEqual(list(days), ["2023-12-04", "2026-07-01"])
        for tape in days.values():
            self.assertEqual(tape[:, 0].tolist(), [1, 55801, 82800])
            self.assertTrue(np.isnan(tape[:, 3:]).all())
        # The next second begins the scheduled trading break.
        with self.assertRaises(ValueError):
            list(ticks.sessionize(rows.tail(1).assign(utc=lambda x: x.utc + 1)))
        with self.assertRaises(ValueError):
            list(ticks.sessionize(pd.concat([rows, rows.tail(1)])))

    def test_annual_labels_use_the_observation_interval_not_its_end(self):
        a = np.array([[1, 100], [60, 101], [61, 102], [82800, 99]])
        annual = np.array(
            [[0, 100, 101, 100, 101, 10], [1, 102, 102, 102, 102, 1], [1379, 98, 99, 98, 99, 2]]
        )
        q = ticks.coverage("2023-12-08", a, annual, ["2023-12-08"])
        self.assertEqual((q["usable"], q["marks"], q["discarded_close"]), (3, 4, 1))
        self.assertTrue(q["roll"] and q["scheduled"])
        self.assertEqual((q["minute_pairs"], q["matching_closes"]), (3, 3))
        self.assertEqual(q["gaps_over_ten"], 2)
        self.assertEqual(q["absent"], 82800 - 4)

    def test_private_reader_contract_and_missing_dates(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "tbbo"
        path.mkdir()
        a = np.array([[1, 5000, 10, np.nan, np.nan]])
        with self.assertRaises(ValueError):
            list(ticks.tapes(root, "tbbo"))
        days = ticks.dates("tbbo")
        for d in days:
            np.save(path / (d + ".npy"), a, allow_pickle=False)
        self.assertEqual(list(dict(ticks.tapes(root, "tbbo"))), list(days))
        a[0, 3] = 5000
        np.save(path / (days[0] + ".npy"), a, allow_pickle=False)
        with self.assertRaises(ValueError):
            list(ticks.tapes(root, "tbbo"))
        with self.assertRaises(ValueError):
            list(ticks.tapes(root, "unknown"))

    def test_reject_unpinned_file_before_decoding(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "ES.zip"
        path.write_bytes(b"not a market archive")
        with self.assertRaisesRegex(ValueError, "Unexpected revision"):
            ticks.read_july(path)
        if find_spec("zstandard"):
            with self.assertRaisesRegex(ValueError, "Unexpected revision"):
                ticks.read_tbbo(path)


if __name__ == "__main__":
    unittest.main()
