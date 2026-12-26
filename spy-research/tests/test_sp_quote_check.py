"""Synthetic SPY quotes, including deliberately unfillable states."""

import csv
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    from quant.sp_quote_check import check, main
    from quant.sp_study import spy_cash

HEADER = "model,date,entry_time,exit_time,side,net\n"
TRADE = "A,2025-05-01,10:00,10:03,1,42\n"
QUOTES = "timestamp,bid,ask,bid_size,ask_size\n"
BOOK = (
    "2025-05-01T14:00:00Z,500,500.02,100,100\n"
    "2025-05-01T14:00:01Z,500.05,500.08,100,100\n"
    "2025-05-01T14:03:00Z,501,501.02,100,100\n"
    "2025-05-01T14:03:01Z,500.78,500.81,100,100\n"
)


def replay(book=BOOK, trades=TRADE):
    return check(StringIO(HEADER + trades), iter((QUOTES + book).splitlines(True)))


@unittest.skipUnless(RESEARCH, "requires the research extra")
class QuoteCheck(unittest.TestCase):
    def test_strict_arrivals_spread_impact_both_directions_and_common_support(self):
        trades = "A,2025-05-02,10:00,10:03,1,999\n" + TRADE + "B,2025-05-01,10:00,10:03,-1,-32\n"
        rows, report = replay(trades=trades)
        self.assertEqual(len(rows), 3)
        self.assertFalse(rows[0]["matched"])
        self.assertEqual(rows[0]["base_entry_status"], "stale")
        for row, base, stress in (
            (rows[1], spy_cash(500.02, 501, 1), spy_cash(500.08, 500.78, 1)),
            (rows[2], spy_cash(500, 501.02, -1), spy_cash(500.05, 500.81, -1)),
        ):
            self.assertTrue(row["matched"])
            for scenario, cash in (("base", base), ("stress", stress)):
                for field in ("entry", "exit", "fees", "net"):
                    self.assertEqual(row[f"{scenario}_{field}"], cash[field])
        model = report["models"]["A"]
        self.assertEqual((model["scheduled"], model["matched"], model["unmatched"]), (2, 1, 1))
        self.assertEqual(model["matched_usd"]["net"], 42)
        self.assertEqual(model["matched_usd"]["base_net"], rows[1]["base_net"])
        self.assertEqual(model["rejected_legs"], {"stale": 4})

    def test_winter_seconds_nanosecond_resolution_latest_touch_and_size(self):
        trades = "A,2025-01-06,10:00:05,10:00:35,1,12\n"
        book = (
            "2025-01-06T15:00:05.999999998Z,499,500,100,100\n"
            "2025-01-06T15:00:05.999999999+00:00,497,498,1,100\n"
            "2025-01-06T15:00:35Z,501,502,100,1\n"
        )
        (row,), report = replay(book, trades)
        self.assertEqual(row["base_entry_touch"], 498)
        self.assertEqual(row["base_exit_touch"], 501)
        self.assertEqual(row["base_entry_spread"], 1)
        self.assertEqual(row["base_exit_shares"], 100)
        self.assertEqual(row["base_net"], spy_cash(498, 501, 1)["net"])
        self.assertIsNone(row["stress_net"])
        self.assertFalse(row["matched"])
        self.assertTrue(all(v is None for v in report["models"]["A"]["matched_usd"].values()))

    def test_bad_latest_state_never_falls_back(self):
        for data, reason in (
            ("501,500,100,100", "locked_or_crossed"),
            ("500,500,100,100", "locked_or_crossed"),
            ("500,501,100,99", "insufficient_size"),
            ("nan,501,100,100", "invalid"),
            ("500,inf,100,100", "invalid"),
            ("-1,501,100,100", "invalid"),
            ("500,501,0,100", "invalid"),
            ("500,501,100.5,100", "invalid"),
        ):
            with self.subTest(data=data):
                book = BOOK.replace("14:00:01Z", "14:00:00.9Z," + data + "\n2025-05-01T14:00:01Z")
                (row,), _ = replay(book)
                self.assertEqual(row["base_entry_status"], reason)
                self.assertIsNone(row["base_net"])
                self.assertIsNotNone(row["stress_net"])

    def test_ambiguous_and_missing_states(self):
        (row,), _ = replay("2025-05-01T14:00:00.000+00:00,500,501,100,100\n" + BOOK)
        self.assertEqual(row["base_entry_status"], "ambiguous")
        self.assertIsNone(row["base_net"])
        (row,), _ = replay("")
        self.assertEqual(row["base_entry_status"], "missing")
        self.assertIsNone(row["stress_net"])

    def test_malformed_or_unordered_input_fails_even_after_final_arrival(self):
        for book in (BOOK.replace("Z", ""), BOOK.replace("Z", "-04:00"), BOOK + BOOK):
            with self.assertRaises(ValueError):
                replay(book)
        for trade in (
            TRADE.replace(",1,", ",0,"),
            TRADE.replace("42", "nan"),
            TRADE.replace("10:03", "09:59"),
        ):
            with self.assertRaises(ValueError):
                replay(trades=trade)

    def test_cli_preserves_inputs(self):
        with TemporaryDirectory() as d, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            trades, quotes, out = Path(d) / "trades.csv", Path(d) / "quotes.csv", Path(d) / "audit"
            trades.write_text(HEADER + TRADE)
            quotes.write_text(QUOTES + BOOK)
            main([str(trades), str(quotes), "--out", str(out)])
            summary = json.loads((out / "summary.json").read_text())
            self.assertEqual(summary["models"]["A"]["matched"], 1)
            with (out / "trades.csv").open() as handle:
                self.assertEqual(next(csv.DictReader(handle))["matched"], "True")
            with self.assertRaises(SystemExit):
                main([str(trades), str(quotes), "--out", d])
            self.assertEqual(trades.read_text(), HEADER + TRADE)
            self.assertEqual(quotes.read_text(), QUOTES + BOOK)
