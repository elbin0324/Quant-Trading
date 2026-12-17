import csv
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np

    from quant.m2_tape import extract
    from quant.snapshots import ODD_WEEK

JAN = "Zipped data 2021/TOS Kaggle data week ending 2021 01 01.csv"
HEADER = "ID,TimeStamp,/ES,/NQ,/RTY,VIX\n"


@unittest.skipUnless(RESEARCH, "install the optional research dependencies")
class TapeTests(unittest.TestCase):
    def convert(self, files):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        archive = root / "archive.zip"
        with ZipFile(archive, "w") as source:
            for name, content in files.items():
                source.writestr(name, content)
        out = root / "tape"
        stats = extract(archive, out)
        self.assertEqual(stats, json.loads((out / "audit.json").read_text()))
        with (out / "coverage.csv").open() as source:
            audit = list(csv.DictReader(source))
        blocks = {p.stem: np.load(p) for p in out.glob("*.npy")}
        self.assertEqual(sorted(blocks), [a["session"] for a in audit])
        return stats, blocks, audit

    def test_session_clock_headerless_and_year_overlap(self):
        data = (
            "\ufeff1,2020-12-27 17:59:59,3650,12500,2000,22\n"
            "2,2020-12-27 18:00:00.000,3650.25,12500.5,2000.3,23\n"
            "3,2020-12-28 00:00:00,3651,12501,2001,22\n"
            "4,2020-12-28 16:59:59,3652,12502,2002,21\n"
            "5,2020-12-28 17:00:00,3653,12503,2003,21\n"
            "6,2020-12-31 18:00:00,3654,12504,2004,21\n"
            "7,2021-01-01 18:00:00,3655,12505,2005,21\n"
        )
        stats, blocks, audit = self.convert(
            {JAN: data, JAN.replace("2021/", "2020/"): data, JAN.split("/")[1]: data}
        )
        self.assertEqual(stats["files"], 1)
        self.assertEqual(stats["outside"], 3)
        self.assertEqual(stats["written"], 4)
        self.assertEqual(set(blocks), {"2020-12-28", "2021-01-01"})
        rows = blocks["2020-12-28"]
        self.assertEqual(rows.dtype, np.float64)
        np.testing.assert_equal(rows[:, 0], [0, 21600, 82799])
        np.testing.assert_equal(rows[0], [0, 3650.25, 12500.5, 2000.3, np.nan])
        self.assertEqual(audit[0]["gaps_gt_30s"], "2")

    def test_reverse_tabs_us_stamps_optional_fields(self):
        data = (
            HEADER + "4,9/9/2024 9:31:00,5500,19003,2000,0\n"
            "3,9/9/2024 9:30:06,5500,19002,0,NaN\n"
            "2,9/9/2024 9:30:03,5500,19001,2000.01,20\n"
            "1,9/9/2024 9:30:00,5500,19000,2000.1,20.5\n"
        ).replace(",", "\t")
        stats, blocks, audit = self.convert({ODD_WEEK: data})
        self.assertEqual(stats["reversed_files"], 1)
        rows = blocks["2024-09-09"]
        np.testing.assert_equal(rows[:, 0], [55800, 55803, 55806, 55860])
        np.testing.assert_equal(rows[:, 3], [2000.1, np.nan, np.nan, 2000])
        np.testing.assert_equal(rows[:, 4], [20.5, 20, np.nan, np.nan])
        self.assertEqual(audit[0]["rth_longest_es_flat_s"], "6")

    def test_bad_rows_and_cross_file_order(self):
        bad = (
            "1,2021-01-01 10:00:00,3650,12500\n"
            "2,2021-01-01 10:00:03.100,3650,12500\n"
            "3,2021-01-01 10:01,3650,12500\n"
            "4,1/1/2021 10:02,3650,12500\n"
            "5,2021-01-01 10:00:03,0,12500\n"
            "6,2021-01-01 10:00:04,3650,inf\n"
            "7,2021-01-01 10:00:05,3650.26,12500\n"
            "8,2021-01-01 10:00:06,3650,12500.10\n"
            "9,2021-01-01 10:00:07,4500,12500\n"
            "10,2021-01-01 10:00:08,3650,20000\n"
            "11,2021-01-01 10:00:09,3651,12500\n"
        )
        more = (
            "12,2021-01-01 10:00:09,3652,12502\n"
            "13,2021-01-01 10:00:05,3653,12503\n"
            "14,2021-01-01 10:00:12,3654,12504\n"
        )
        stats, blocks, _ = self.convert({JAN: bad, JAN.replace("01.csv", "08.csv"): more})
        self.assertEqual(stats["bad_timestamp"], 3)
        self.assertEqual(stats["invalid_price"], 4)
        self.assertEqual(stats["outlier"], 2)
        self.assertEqual(stats["duplicate"], 1)
        self.assertEqual(stats["backwards"], 1)
        np.testing.assert_equal(blocks["2021-01-01"][:, 1], [3650, 3651, 3654])

    def test_unknown_schema(self):
        with self.assertRaisesRegex(ValueError, "unknown columns"):
            self.convert({JAN: "ID,TimeStamp,/NQ,/ES\n"})

    def test_known_quote_replay_leaves_gap(self):
        name = "Zipped data 2026/TOS Kaggle data week ending 2026 07 24.csv"
        data = (
            "1,2026-07-22 20:39:23,7544,29240.75\n"
            "2,2026-07-22 20:39:26,7544,30068.5\n"
            "3,2026-07-22 20:39:41,7626,30068.5\n"
            "4,2026-07-22 20:39:44,7543.75,29238.25\n"
        )
        stats, blocks, audit = self.convert({name: data})
        self.assertEqual(stats["replayed_quote"], 2)
        np.testing.assert_equal(blocks["2026-07-23"][:, 0], [9563, 9584])
        self.assertEqual(audit[0]["max_gap_s"], "21")
