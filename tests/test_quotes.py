import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.quotes import HEADER, Quote, format_quote, parse_quote, read_quotes

ROW = "2026-01-02T14:30:00Z,21000.25,21000.50,2,3"


class QuoteTests(unittest.TestCase):
    def test_units_and_round_trip(self):
        quote = parse_quote("2026-01-02T09:30:00-05:00,21000.2500,21000.5,2,3\r\n")
        self.assertEqual(quote, Quote(datetime(2026, 1, 2, 14, 30, tzinfo=UTC), 84001, 84002, 2, 3))
        self.assertIs(quote.ts.tzinfo, UTC)
        self.assertEqual(quote.mid, 84001.5)
        self.assertEqual(format_quote(quote), ROW)
        self.assertEqual(parse_quote(format_quote(quote)), quote)

    def test_microseconds_and_whole_points(self):
        quote = parse_quote("2026-01-02T14:30:00.000001Z,99.75,100,1,4")
        self.assertEqual((quote.ts.microsecond, quote.bid, quote.ask), (1, 399, 400))
        self.assertEqual(parse_quote(format_quote(quote)), quote)

    def test_invalid_timestamp(self):
        for stamp in (
            "",
            "2026-01-02",
            "2026-01-02T14:30:00",
            "2026-02-30T14:30:00Z",
            "2026-01-02T14:30:00.1234567Z",
            "2026-01-02T14:30:00+01:60",
            "0001-01-01T00:00:00+01:00",
        ):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "timestamp"):
                parse_quote(stamp + ",1,2,3,4")

    def test_invalid_fields(self):
        for fields in (
            "1,2,3",
            "1,2,3,4,5",
            "1,,3,4",
            "0,1,2,3",
            "-1,1,2,3",
            "1,1,1,1",
            "2,1,1,1",
            "NaN,2,1,1",
            "1,Inf,1,1",
            "1,1e99999999,1,1",
            "1.25000000000000000001,2,1,1",
            "1,2.01,1,1",
            "1,2,0,1",
            "1,2,-1,2",
            "1,2,1,1.0",
            "1,2,1,1_0",
            "1,2,1,",
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                parse_quote("2026-01-02T14:30:00Z," + fields)

    def test_file_order(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "quotes.csv"
            earlier = ROW.replace("14:30:00Z", "15:29:59+01:00")
            path.write_bytes("\r\n".join((HEADER, ROW, ROW, earlier)).encode())
            quotes = read_quotes(path)
            self.assertEqual(next(quotes), parse_quote(ROW))
            self.assertEqual(next(quotes), parse_quote(ROW))
            with self.assertRaisesRegex(ValueError, r":4: .*nondecreasing"):
                next(quotes)

    def test_required_header_and_rows(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "quotes.csv"
            for content, error in (
                ("", "header"),
                (ROW, "header"),
                (HEADER + " \n" + ROW, "header"),
                (HEADER + "\n", "at least one"),
                (HEADER + "\n" + ROW + "\n\n", ":3:"),
            ):
                path.write_text(content)
                with self.subTest(content=content), self.assertRaisesRegex(ValueError, error):
                    list(read_quotes(str(path)))
