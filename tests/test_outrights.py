import csv
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.bars import read_days
from quant.outrights import extract

HEADER = "timestamp,rtype,publisher_id,instrument_id,open,high,low,close,volume,symbol"


def minute(stamp, symbol="MNQH5", volume=1, price="100.250000000"):
    return f"{stamp}:00.000000000Z,33,1,123,{price},101,100,100.5,{volume},{symbol}"


class Outrights(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name, "raw.csv")
        self.output = Path(temp.name, "data", "active.csv")
        self.audit = self.output.with_suffix(".contracts.csv")

    def select(self, *rows):
        self.source.write_text("\n".join((HEADER, *rows, "")), encoding="utf-8")
        extract(self.source, self.output)
        with self.audit.open(newline="", encoding="utf-8") as stream:
            return list(csv.reader(stream))[1:]

    def test_preceding_observed_volume_and_dst_match_bar_reader(self):
        # The US changes clocks between Friday and Monday.
        opening = datetime(2025, 3, 10, 13, 30, tzinfo=UTC)
        monday = [
            minute((opening + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M")) for i in range(390)
        ]
        audit = self.select(
            minute("2025-03-07T14:29", "MNQM5", 1000),
            minute("2025-03-07T14:30", volume=7),
            minute("2025-03-07T14:30", "MNQM5", 10),
            minute("2025-03-07T14:30", "MNQH5-MNQM5", 9999, "-120.25"),
            minute("2025-03-07T20:59", volume=4),
            minute("2025-03-07T21:00", "MNQM5", 1000),
            minute("2025-03-08T14:30", "MNQM5", 1000),
            minute("2025-03-10T13:30", "MNQM5", 900, "101"),
            *monday,
            minute("2025-03-11T13:30", "MNQM5", 100, "101"),
        )
        self.assertEqual(
            audit,
            [
                ["2025-03-10", "MNQH5", "390", "2025-03-07", "11"],
                ["2025-03-11", "MNQM5", "1", "2025-03-10", "900"],
            ],
        )
        day = date(2025, 3, 10)
        bars = read_days(self.output, day, day)[day]
        self.assertEqual((len(bars), bars[0].ts, bars[0].open), (390, opening, 401))
        self.assertEqual(
            self.output.read_text().splitlines()[1].split(",")[0], "2025-03-10 09:30:00"
        )

    def test_lexical_tie_break_no_same_day_replacement_for_missing_or_partial(self):
        audit = self.select(
            minute("2025-03-10T13:30", "MNQM5", 2),
            minute("2025-03-10T13:30", "MNQH5", 2),
            minute("2025-03-11T13:30", "MNQM5", 300),
            minute("2025-03-12T13:30", "MNQH5", 500),
            minute("2025-03-12T13:31", "MNQM5", 6),
        )
        self.assertEqual(
            audit,
            [
                ["2025-03-11", "MNQH5", "0", "2025-03-10", "2"],
                ["2025-03-12", "MNQM5", "1", "2025-03-11", "300"],
            ],
        )
        lines = self.output.read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].startswith("2025-03-12 09:31:00,"))

    def test_malformed_candidate_leaves_both_existing_files_intact(self):
        first = minute("2025-03-10T13:30")
        second = minute("2025-03-11T13:30")
        self.select(first, second)
        original = self.output.read_bytes(), self.audit.read_bytes()
        other = minute("2025-03-11T13:30", "MNQM5")
        for bad in (
            second,
            first,
            other + ",extra",
            other.replace("MNQM5", "NQM5"),
            other.replace(".000000000Z", ".000000001Z"),
            other.replace("Z,", ","),
            other.replace("33,1,123", "32,1,123"),
            other.replace("33,1,123", "33,1,0"),
            other.replace("100.250000000", "100.2"),
            other.replace("100.5", "102"),
            other.replace(",1,MNQM5", ",0,MNQM5"),
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "raw.csv:4:"):
                self.select(first, second, bad)
            self.assertEqual(original, (self.output.read_bytes(), self.audit.read_bytes()))

    def test_header_insufficient_history_and_path_collisions(self):
        self.source.write_text("timestamp,prices\n")
        with self.assertRaisesRegex(ValueError, "expected header"):
            extract(self.source, self.output)
        with self.assertRaisesRegex(ValueError, "no bars"):
            self.select(minute("2025-03-10T13:30"))
        self.assertFalse(self.output.exists())
        self.assertFalse(self.audit.exists())
        for path in (self.output, self.audit):
            with self.assertRaisesRegex(ValueError, "distinct"):
                extract(path, self.output)
