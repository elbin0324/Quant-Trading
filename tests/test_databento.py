"""Offline converter tests with invented rows and instrument IDs."""

import csv
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.databento import convert
from quant.quotes import read_quotes

ROW = {
    "ts_recv": "2026-10-05T14:00:00.123456001Z",
    "rtype": "1",
    "publisher_id": "1",
    "instrument_id": "12345",
    "flags": "128",
    "action": "A",
    "ask_px_00": "21000.500000000",
    "bid_px_00": "21000.250000000",
    "bid_sz_00": "7",
    "ask_sz_00": "3",
    "symbol": "MNQZ6",
}


class DatabentoTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "sample.csv"
        self.dest = self.source.with_name("quotes.csv")

    def write(self, *rows):
        with self.source.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    def reject(self, error, **kwargs):
        with self.assertRaisesRegex(ValueError, error):
            convert(self.source, self.dest, **{"symbol": "MNQZ6", **kwargs})
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def test_cli_preserves_ties_and_quarter_ticks(self):
        later = dict(ROW, ts_recv="2026-10-05T14:00:00.123456999+00:00", bid_sz_00="2")
        self.write(ROW, later, dict(later, bid_sz_00="9"))
        result = subprocess.run(
            [sys.executable, "-m", "quant.databento", self.source, self.dest, "--symbol", "MNQZ6"],
            capture_output=True,
            check=True,
            text=True,
        )
        self.assertIn("3 MNQZ6 quotes", result.stdout)
        quotes = list(read_quotes(self.dest))
        self.assertEqual([q.bid_size for q in quotes], [7, 2, 9])
        self.assertEqual([q.ts.microsecond for q in quotes], [123456] * 3)
        self.assertEqual((quotes[0].bid, quotes[0].ask, quotes[0].ask_size), (84001, 84002, 3))
        self.assertIn("2026-10-05T14:00:00.123456Z,21000.25,21000.50,7,3", self.dest.read_text())

    def test_id_only_requires_independent_verification(self):
        row = ROW.copy()
        del row["symbol"]
        self.write(row)
        self.reject("verified --instrument-id")
        self.reject("mismatch", instrument_id=42)
        count = convert(self.source, self.dest, symbol="MNQZ6", instrument_id=12345)
        self.assertEqual(count, 1)

    def test_minimal_export(self):
        row = {
            k: ROW[k]
            for k in ("symbol", "ts_recv", "bid_px_00", "ask_px_00", "bid_sz_00", "ask_sz_00")
        }
        self.write(row)
        self.reject("missing instrument_id", instrument_id=12345)
        self.assertEqual(convert(self.source, self.dest, symbol="MNQZ6"), 1)

    def test_wrong_symbol_or_roll(self):
        for symbol in ("ESZ6", "MNQ.FUT", "MNQ.v.0", "MNQZ6-MNQH7", "MNQA6", ""):
            with self.subTest(symbol=symbol):
                self.write(dict(ROW, symbol=symbol))
                self.reject("quarterly", symbol=symbol)
        self.write(ROW, dict(ROW, symbol="MNQH7"))
        self.reject(":3: expected raw symbol", instrument_id=12345)
        self.write(ROW, dict(ROW, instrument_id="12346"))
        self.reject(":3: instrument_id mismatch")

    def test_rejects_bad_timestamps_and_nanosecond_reversal(self):
        for ts in (
            "2026-10-05T14:00:00.123456000Z",
            "2026-10-05T14:00:00.123456Z",
            "2026-10-05T13:59:59Z",
            "2026-10-05T14:00:00+01:00",
            "2026-10-05T14:00:00",
            "2026-10-05T14:00:00.1234567890Z",
            "2026-10-32T14:00:00Z",
            "1791208800123456789",
        ):
            with self.subTest(ts=ts):
                self.write(ROW, dict(ROW, ts_recv=ts))
                self.reject(":3: ")

    def test_rejects_bad_book_or_metadata_without_partial_output(self):
        for field, values in {
            "bid_px_00": ["0", "", "21000.01", "21000.50", "21001", "NaN"],
            "ask_px_00": ["9223372036854775807", "21000500000000", "1e8"],
            "bid_sz_00": ["0", "-2", "2.0"],
            "ask_sz_00": ["4294967295", "3\n"],
            "instrument_id": ["", "0", "4294967296"],
            "publisher_id": ["2"],
            "rtype": ["10"],
            "action": ["R"],
            "flags": ["132", "136", "256", ""],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.write(ROW, dict(ROW, **{field: value}))
                    self.reject(r":\d+: ")

    def test_missing_fields_and_malformed_csv(self):
        header = ",".join(ROW) + "\n"
        for data in (
            "",
            header,
            header.replace("ask_px_00", "other"),
            header.replace("ask_px_00", "bid_px_00"),
            header + "\n",
            header + '"unclosed',
            header + ",".join(ROW.values()) + ",extra",
        ):
            with self.subTest(data=data):
                self.source.write_text(data)
                self.reject("sample.csv:")

    def test_no_overwrite(self):
        self.write(ROW)
        self.dest.write_text("existing")
        for destination in (self.source, self.dest):
            original = destination.read_bytes()
            with self.assertRaises(FileExistsError):
                convert(self.source, destination, symbol="MNQZ6")
            self.assertEqual(destination.read_bytes(), original)
