"""Clock and data quality checks on synthetic records only."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(module) for module in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools.m5_book import COLUMNS, NS, SESSION, TICK, audit, check_file, prior, streams


@unittest.skipUnless(RESEARCH, "needs research extra")
class TestBook(unittest.TestCase):
    def test_strict_time_four_second_limit_and_ties(self):
        times = np.array([5, 5, 8]) * NS
        clocks = np.array([5 * NS, 8 * NS, 12 * NS - 1, 12 * NS])
        idx, valid = prior(times, clocks)
        np.testing.assert_array_equal(valid, [False, True, True, False])
        np.testing.assert_array_equal(idx[valid], [1, 2])

    def sample(self):
        # November 4 at 18:00 Eastern is Nov 4 at 23:00 UTC.
        start = 1762297200 * NS

        def row(s, px, action="A", flags=128, symbol="ESZ5"):
            return [
                start + s * NS,
                10,
                1,
                294973,
                action,
                px * TICK,
                flags,
                px * TICK,
                (px + 1) * TICK,
                4,
                5,
                symbol,
            ]

        return pd.DataFrame(
            [
                row(1, 20000),
                row(2, 20000, "T", 0),
                row(3, 20003, flags=160),
                row(4, 20005, symbol="ESH6"),
                row(5, 20005, "T", 0),
                row(5, 20005),
                row(8, 20006, "T", 0),
                row(8, 20006),
            ],
            columns=COLUMNS,
        )

    def test_comparison_time_is_relative_to_unchanged_capture(self):
        self.assertEqual(int(SESSION.timestamp()), 1762297200)
        tape = np.array([[5, 5000], [6, 5000.25], [9, 5000]])
        original = tape.copy()
        report = audit(tape, self.sample())
        np.testing.assert_array_equal(tape, original)
        self.assertEqual(report["snapshots"], 2)
        self.assertEqual(report["completed_quotes"], 3)
        self.assertEqual(report["trade_prints"], 3)
        by_offset = {r["offset_s"]: r for r in report["comparison"]}
        # The only prior book at t=5 has age 4s. The t=5 trade is invisible until t>5.
        self.assertEqual(by_offset[0]["quotes"], 1)
        self.assertEqual(by_offset[0]["inside"], 0)
        self.assertEqual(by_offset[0]["equal"], 1)
        self.assertEqual(by_offset[-2]["inside"], 2)
        self.assertEqual(by_offset[-2]["equal"], 1)
        self.assertEqual(by_offset[3]["quotes"], 1)
        self.assertEqual(report["common_snapshots"], 0)

    def test_invalid_inputs_rejected(self):
        for column, value in [
            ("bid_sz_00", 0),
            ("ask_px_00", 20000 * TICK),
            ("bid_px_00", 20000 * TICK + 1),
            ("instrument_id", 1),
            ("ts_recv", 1762297210 * NS),
        ]:
            with self.subTest(column=column), self.assertRaises(ValueError):
                frame = self.sample()
                frame.loc[0, column] = value
                streams(frame)
        with self.assertRaisesRegex(ValueError, "No overlapping"):
            audit(np.array([[30, 5000]]), self.sample())

    def test_hash_before_parsing(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "example"
            source.write_bytes(b"unknown")
            with self.assertRaisesRegex(ValueError, "Unexpected revision"):
                check_file(source, "0" * 64)
