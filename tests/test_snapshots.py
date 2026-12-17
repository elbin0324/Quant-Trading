from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from quant.snapshots import FINAL_WEEK, ODD_WEEK, extract

NAME = "Zipped data 2021/TOS Kaggle data week ending 2021 01 08.csv"


class SnapshotTests(TestCase):
    def run_archive(self, files, **kwargs):
        with TemporaryDirectory() as folder:
            archive = Path(folder) / "test.zip"
            output = Path(folder) / "out.csv"
            with ZipFile(archive, "w") as source:
                for name, content in files.items():
                    source.writestr(name, content)
            stats = extract(archive, output, **kwargs)
            return stats, output.read_text().splitlines()

    def test_filter_and_order(self):
        rows = [
            ("09:29:59", "12345"),
            ("09:30:00", "12345.25"),
            ("09:30:00", "12345.75"),
            ("09:30:09", "12345.50"),
            ("09:30:06", "12345"),
            ("09:30:12", "0"),
            ("09:30:13", "-2"),
            ("09:30:14", "12345.255"),
            ("09:30:15", "NaN"),
            ("09:30:16", "18000"),
            ("16:00:00", "12345.7500"),
            ("16:00:01", "12345"),
        ]
        body = "".join(
            f"{i},2021-01-04 {time}.000,100,{price},0\r\n" for i, (time, price) in enumerate(rows)
        )
        stats, lines = self.run_archive({NAME: "\ufeff" + body, NAME.split("/", 1)[1]: body})
        self.assertEqual(
            lines,
            [
                "timestamp,nq_ticks",
                "2021-01-04 09:30:00,49381",
                "2021-01-04 09:30:09,49382",
                "2021-01-04 16:00:00,49383",
            ],
        )
        self.assertEqual(
            stats,
            dict(
                files=1,
                headerless=1,
                rows=12,
                days=1,
                written=3,
                outside=2,
                invalid_price=4,
                outlier=1,
                duplicate=1,
                backwards=1,
            ),
        )

    def test_variants_and_year_boundary(self):
        stats, lines = self.run_archive(
            {
                ODD_WEEK.replace("013csv.csv", "06.csv"): "1,2024-09-06 12:00:00,1,19000\n",
                FINAL_WEEK: "ID,TimeStamp,/ES,/NQ\n3,2026-01-01 11:00:00,1,22000\n"
                "2,2025-12-31 11:00:00,1,21999\n1,2025-12-31 10:00:00,1,21998\n",
                ODD_WEEK: "\ufeffID\tTimeStamp\t/ES\t/NQ\n1\t9/7/2024 11:00:00\t1\t19000\n"
                "2\t9/9/2024 9:30:00\t1\t19001\n",
            }
        )
        self.assertEqual(
            lines[1:],
            [
                "2024-09-06 12:00:00,76000",
                "2024-09-09 09:30:00,76004",
                "2025-12-31 10:00:00,87992",
                "2025-12-31 11:00:00,87996",
            ],
        )
        self.assertEqual(stats["reversed_files"], 1)
        self.assertEqual(stats["outside"], 2)

    def test_unknown_schema(self):
        with self.assertRaisesRegex(ValueError, "unknown columns"):
            self.run_archive({NAME: "ID,TimeStamp,/NQ,/ES\n"})

    def test_es_uses_third_field_and_ignores_invalid_nq(self):
        body = (
            "ID,TimeStamp,/ES,/NQ\n"
            "1,2021-01-04 09:30:00,3725.25,NaN\n"
            "2,2021-01-04 10:00:00,3725.10,12345.50\n"
            "3,2021-01-04 16:00:00,3725.75,12345.25\n"
        )
        stats, lines = self.run_archive({NAME: body}, symbol="ES")
        self.assertEqual(stats["invalid_price"], 1)
        self.assertEqual(
            lines,
            [
                "timestamp,es_ticks",
                "2021-01-04 09:30:00,14901",
                "2021-01-04 16:00:00,14903",
            ],
        )

    def test_unknown_symbol(self):
        with self.assertRaisesRegex(ValueError, "expected symbol"):
            self.run_archive({}, symbol="MES")

    def test_spy_exact_decimal_prices_and_bounds(self):
        body = (
            "ID,TimeStamp,/ES,/NQ,/RTY,SPY,QQQ\n"
            "1,2021-01-04 09:30:00,3700,12000,1987,371.1250,300\n"
            "2,2021-01-04 09:30:03,3700,12000,1987,NaN,300\n"
            "3,2021-01-05 09:30:00,3700,12000,1987,99.99999999999999999,300\n"
            "4,2021-01-05 09:30:03,3700,12000,1987,100,300\n"
            "5,2021-01-06 09:30:00,3700,12000,1987,2000.00000000000000001,300\n"
            "6,2021-01-06 16:00:00,3700,12000,1987,2000.00,300\n"
        )
        stats, lines = self.run_archive({NAME: body}, symbol="SPY")
        self.assertEqual(stats["invalid_price"], 1)
        self.assertEqual(stats["outlier"], 2)
        self.assertEqual(
            lines,
            [
                "timestamp,spy_price",
                "2021-01-04 09:30:00,371.1250",
                "2021-01-05 09:30:03,100",
                "2021-01-06 16:00:00,2000.00",
            ],
        )

    def test_spy_schema(self):
        with self.assertRaisesRegex(ValueError, "expected SPY"):
            self.run_archive({NAME: "ID,TimeStamp,/ES,/NQ,SPY,QQQ\n"}, symbol="SPY")
