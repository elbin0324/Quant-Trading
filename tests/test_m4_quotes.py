import unittest
from io import StringIO

from quant.m4_quotes import HEADER, summarize


def event(s, quote=False, value="5000.00"):
    prefix = f"2025-01-10T15:00:{s:09.6f}Z,2025-01-10T15:00:{int(s):02d}Z"
    if quote:
        return prefix + f",MES,20250321,12,{value},5000.50,7,13,,"
    return prefix + f",ES,20250321,34,,,,,{value},2"


def run(*data):
    return summarize(StringIO("\n".join([HEADER, *data])))


class BookTests(unittest.TestCase):
    def test_right_at_boundary_is_next_interval(self):
        result = run(
            event(0.1),
            event(0.1, True),
            event(1, True, "5000.25"),
            event(1.1, False, "5000.50"),
            event(2),
        )
        self.assertEqual((result["paired"], result["boundaries"]), (2, 2))
        self.assertEqual(result["ticks"]["spread"], dict(mean=1.5, p50=1, p95=2, p99=2))
        self.assertEqual(result["ticks"]["buy_minus_es"]["mean"], 1)
        self.assertEqual(result["ticks"]["es_minus_sell"]["mean"], 0.5)

    def test_no_stale_carry_or_lookahead(self):
        result = run(event(0.01), event(1, True), event(4.5))
        self.assertEqual(result["es_only"], 1)
        self.assertEqual(result["mes_only"], 1)
        self.assertEqual(result["neither"], 2)
        self.assertEqual(result["paired"], 0)
        self.assertIsNone(result["ticks"]["spread"])

    def test_source_age_received_in_time_but_old_at_boundary(self):
        result = run(event(0.1, True), event(3.0, True).replace("03Z", "00Z"), event(3), event(4))
        self.assertEqual(result["es_only"], 1)
        self.assertEqual(result["paired"], 0)

    def test_reject_corrupt_data(self):
        q = event(0.3, True)
        for bad in [
            q.replace("5000.00", "5000.50"),
            q.replace("5000.00", "5000.20"),
            q.replace(",7,", ",0,"),
            q.replace(",12,", ",34,"),
            q.replace("20250321", "20250620"),
            event(0.01),
            q.replace(",MES,", ",ES,"),
            q + ",",
            event(0.9, False, "NaN"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run(event(0.2), bad, event(2))
        with self.assertRaises(ValueError):
            run(event(0.2), q)
