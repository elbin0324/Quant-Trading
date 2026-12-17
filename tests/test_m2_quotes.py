"""Synthetic trade prints only. No model outputs or external files required."""

import json
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np

    from quant.m2_quotes import check, main, one_second

HEADER = "timestamp,last,bid,ask,volume\n"
DAY = "2026-05-01"
BOOK = (
    "2026-05-01 06:00:00,7000,7000,7000.25,2\n"
    "2026-05-01 06:00:01,7000.5,7000.25,7000.5,1\n"
    "2026-05-01 06:00:01,7001,7000.75,7001,1\n"
    "2026-05-01 06:00:03,7002,7002,7002.25,1\n"
    "2026-05-01 06:00:04,7003,7003,7003.25,1\n"
    "2026-05-01 06:00:20,7004,7004,7004.25,2\n"
    "2026-05-01 06:00:24,7005,7005,7005.25,1\n"
)
FIELDS = "date,s,entry_s,exit_s,side,entry,exit,net,strategy\n"
LONG = "2026-05-01,46790,46800,46820,1,7000,7004,16.28,selected\n"
SHORT = "2026-05-01,46790,46800,46820,-1,7000,7004,-23.72,ranked\n"


@unittest.skipUnless(RESEARCH, "needs research extra")
class TestQuoteSensitivity(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / f"{DAY}.csv"
        self.file.write_text(HEADER + BOOK)
        self.ledger = self.folder / "ledger.csv"
        self.ledger.write_text(FIELDS + LONG + SHORT)

    def test_fresh_seconds_and_previous_context(self):
        tos = np.array(
            [
                [46800, 6000, 23000, 2500, np.nan],
                [46802, 6001, 23001, 2501, 16],
                [46817, 6002, 23002, 2502, 17],
                [46825, 6003, 23003, 2503, 18],
            ]
        )
        # Last of ties for a completed second. Never fill idle seconds.
        expected = [
            [46801, 7000, 23000, 2500, np.nan],
            [46802, 7001, 23000, 2500, np.nan],
            [46804, 7002, 23001, 2501, 16],
            [46805, 7003, 23001, 2501, 16],
            [46821, 7004, 23002, 2502, 17],
        ]
        np.testing.assert_equal(one_second(self.folder, DAY, tos), expected)
        self.assertEqual(one_second(self.folder, DAY, tos[3:]).shape, (0, 5))
        with self.assertRaises(ValueError):
            one_second(self.folder, DAY, tos[::-1])

    def test_first_strictly_later_trade_at_the_correct_side(self):
        out = self.folder / "result/quotes.json"
        with redirect_stdout(StringIO()):
            main([str(self.folder), str(self.ledger), "--out", str(out)])
        report = json.loads(out.read_text())
        buy, sell = report["trades"]
        self.assertEqual(buy["entry"], dict(delay=1, status="ok", prints_in_second=2))
        self.assertEqual(buy["exit"]["delay"], 4)
        self.assertEqual((buy["quote_net"], buy["stress_net"]), (21.28, 18.78))
        self.assertEqual((sell["quote_net"], sell["stress_net"]), (-26.22, -28.72))
        self.assertEqual(report["strategies"]["ranked"]["original_net"], -23.72)
        self.assertIsNone(report["strategies"]["first"]["quote_net"])
        self.assertNotIn("7000.5", out.read_text())

    def test_missing_file_outside_sample_and_no_late_substitution(self):
        self.ledger.write_text(
            FIELDS
            + LONG
            + LONG.replace("46820", "46815")
            + LONG.replace(DAY, "2026-05-04")
            + LONG.replace(DAY, "2026-05-18")
        )
        result = check(self.folder, self.ledger)
        stats = result["strategies"]["selected"]
        self.assertEqual((stats["scheduled"], stats["matched"], stats["unmatched"]), (3, 1, 2))
        self.assertEqual(
            stats["reasons"],
            {
                "exit_no_print": 1,
                "entry_missing_file": 1,
                "exit_missing_file": 1,
            },
        )
        self.assertEqual(stats["original_net"], 16.28)
        self.assertIsNone(result["trades"][1]["quote_net"])

    def test_locked_or_crossed_first_print_cannot_be_skipped(self):
        for bid in ("7000.5", "7001"):
            self.file.write_text(HEADER + BOOK.replace("7000.25,7000.5", f"{bid},7000.5"))
            trade = check(self.folder, self.ledger)["trades"][0]
            self.assertEqual(trade["entry"]["status"], "locked_or_crossed")
            self.assertIsNone(trade["stress_net"])

    def test_same_quote_for_both_legs_is_unmatched(self):
        self.ledger.write_text(FIELDS + LONG.replace("46800,46820", "46816,46817"))
        result = check(self.folder, self.ledger)
        self.assertEqual(result["trades"][0]["status"], "overlap")
        self.assertIsNone(result["strategies"]["selected"]["original_net"])

    def test_only_closed_trades_enter_common_schedule(self):
        self.ledger.write_text(
            FIELDS.strip()
            + ",reason\n"
            + LONG.strip()
            + ",target\n"
            + "2026-05-01,46770,,46800,1,,,0,selected,cancel\n"
            + "2026-05-01,46780,46800,82800,1,7000,,,selected,unresolved\n"
        )
        result = check(self.folder, self.ledger)
        self.assertEqual(result["excluded_attempts"]["selected"], {"cancel": 1, "unresolved": 1})
        self.assertEqual(result["strategies"]["selected"]["scheduled"], 1)

    def test_bad_trade_files(self):
        for book in (
            BOOK + BOOK,
            BOOK.replace("06:00:00", "06:00:00.5"),
            BOOK.replace(DAY, "2026-05-02"),
            BOOK.replace("7000.25", "7000.3"),
        ):
            self.file.write_text(HEADER + book)
            with self.assertRaises(ValueError):
                check(self.folder, self.ledger)
