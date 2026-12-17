import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from quant.sp_sync import sessions


class SnapshotSync(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.spy = self.data / "spy-seconds.csv"
        self.es = self.data / "es.csv"
        self.nq = self.data / "nq.csv"

    def write(self, *rows):
        for i, (path, field) in enumerate(
            [(self.spy, "spy_price"), (self.es, "es_ticks"), (self.nq, "nq_ticks")], start=1
        ):
            path.write_text(f"timestamp,{field}\n" + "".join(f"{r[0]},{r[i]}\n" for r in rows))

    def test_dates_units_gaps_and_chunk_boundaries(self):
        self.write(
            ("2024-03-08 09:30:00", 455.1234, 20001, 70002),
            ("2024-03-08 09:30:09", 455.1234, 20001, 70002),
            ("2024-03-08 16:00:00", 456, 20004, 70000),
            ("2024-03-11 09:31:03", 457, 20005, 70003),
            ("2024-03-12 09:30:01", 458, 20006, 70004),
        )
        for chunk in (1, 2, 5):
            with self.subTest(chunk=chunk), patch("quant.sp_sync._CHUNK", chunk):
                result = list(sessions(self.data))
                self.assertEqual([d for d, _ in result], ["2024-03-08", "2024-03-11", "2024-03-12"])
                np.testing.assert_array_equal(
                    result[0][1],
                    [
                        [0, 455.1234, 5000.25, 17500.5],
                        [9, 455.1234, 5000.25, 17500.5],
                        [23400, 456, 5001, 17500],
                    ],
                )
                np.testing.assert_array_equal(result[1][1], [[63, 457, 5001.25, 17500.75]])
                np.testing.assert_array_equal(result[2][1], [[1, 458, 5001.5, 17501]])

    def test_mismatched_timestamps_and_lengths(self):
        self.write(("2024-03-08 09:30:00", 455, 20000, 70000))
        for times in [[], ["09:30:01"], ["09:30:00", "09:30:03"]]:
            self.nq.write_text(
                "timestamp,nq_ticks\n" + "".join(f"2024-03-08 {t},70000\n" for t in times)
            )
            for chunk in (1, 10):
                with self.subTest(times=times, chunk=chunk), patch("quant.sp_sync._CHUNK", chunk):
                    with self.assertRaises(ValueError):
                        list(sessions(self.data))

    def test_invalid_order_even_across_chunks(self):
        for second in ["09:30:02", "09:30:03"]:
            self.write(
                ("2024-03-08 09:30:03", 455, 20000, 70000),
                ("2024-03-08 " + second, 456, 20001, 70001),
            )
            for chunk in (1, 2):
                with self.subTest(second=second, chunk=chunk), patch("quant.sp_sync._CHUNK", chunk):
                    with self.assertRaisesRegex(ValueError, "strictly increasing"):
                        list(sessions(self.data))

    def test_malformed_timestamp(self):
        for stamp in [
            "2024-02-30 09:30:00",
            "2024-03-08 09:30:00.5",
            "2024-03-08 09:30:60",
            "2024-03-08 09:29:59",
            "2024-03-08 16:00:01",
            "",
        ]:
            self.write((stamp, 455, 20000, 70000))
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                list(sessions(self.data))

    @patch("quant.sp_sync._CHUNK", 1)
    def test_extra_field_at_chunk_boundary(self):
        self.write(
            ("2024-03-08 09:30:00", 455, 20000, 70000),
            ("2024-03-08 09:30:03", 456, 20001, "70001,extra"),
        )
        with self.assertRaises(ValueError):
            list(sessions(self.data))

    def test_bad_prices_or_columns(self):
        for prices in [
            (0, 20000, 70000),
            (455, -1, 70000),
            (455, 20000, "nan"),
            ("inf", 20000, 70000),
            (455, 20000, 70000.5),
            (455, "bad", 70000),
            (455, 20000, "70000,extra"),
        ]:
            self.write(("2024-03-08 09:30:00", *prices))
            with self.subTest(prices=prices), self.assertRaises(ValueError):
                list(sessions(self.data))
        self.write(("2024-03-08 09:30:00", 455, 20000, 70000))
        self.nq.write_text(self.es.read_text())
        with self.assertRaisesRegex(ValueError, "nq_ticks"):
            list(sessions(self.data))
