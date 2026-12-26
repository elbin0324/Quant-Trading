"""No broker access. Exercise real parser, boundary rules and both sides in half ticks."""

import io
import unittest
from datetime import UTC, datetime, timedelta

from quant.m4_quotes import HEADER
from quant.m18_quotes import frames, summarize

START = datetime(2026, 1, 15, 13, 30, tzinfo=UTC)


def feed(values):
    rows = [HEADER]
    for offset, value in enumerate(values):
        if value is None:
            continue
        at = START + timedelta(seconds=offset)
        for s, ident, px in (("ES", 31, 6000 + value), ("MES", 32, 6000)):
            rows.append(
                f"{at:%Y-%m-%dT%H:%M:%S}.000000Z,{at:%Y-%m-%dT%H:%M:%SZ},{s},20260320,{ident},{px:.2f},{px + 0.25:.2f},10,9,,"
            )
    return io.StringIO("\n".join(rows) + "\n")


class PairedBooks(unittest.TestCase):
    def test_exclude_equal_timestamp_and_last_partial(self):
        self.assertEqual(list(frames(feed([0.25, 0, -0.25, 1]))), [(1, -3), (-1, -1), (-3, 1)])
        with self.assertRaisesRegex(ValueError, "fresh"):
            summarize(feed([0.25]))

    def test_half_tick_fee_and_one_tick(self):
        result = summarize(feed([0.25, 0.50, 0.75, -0.25, -0.5, -0.75, 0]))
        self.assertEqual(result["seconds"], dict(total=6, fresh=6, buy=3, sell=3))
        zero = result["by_delay"]["0"]
        self.assertEqual((zero["above_fee"], zero["above_fee_plus_tick"]), (4, 2))
        self.assertEqual(result["by_delay"]["6"]["right_censored"], 6)

    def test_source_gap_censor_reset_wrong_side(self):
        tape = feed([0.25, 0.25, None, 0, 0, 0, 0.75, -0.25, 0, 0, 0, 0, None, 0, 0])
        cases = summarize(tape)["by_delay"]
        self.assertEqual(
            cases["6"],
            dict(
                known=3,
                missing=1,
                favorable=1,
                continuous=0,
                continuous_and_above_fee=0,
                continuous_and_above_fee_plus_tick=0,
                above_fee=1,
                above_fee_plus_tick=1,
                right_censored=0,
            ),
        )
        self.assertEqual(cases["12"]["missing"], 1)
        self.assertEqual(cases["12"]["right_censored"], 2)
        self.assertEqual(summarize(feed([-0.5] * 14))["by_delay"]["12"]["continuous"], 1)

    def test_reject_legacy_last_or_corrupt_books(self):
        original = feed([0, 0]).getvalue()
        for updated in (
            original.replace("31,6000.00,6000.25,10,9,,", "31,,,,,6000.00,1"),
            original.replace("31,6000.00", "31,6000.25"),
            original.replace("31,6000.00", "32,6000.00"),
            original.replace("20260320", "20260321", 1),
        ):
            with self.assertRaises(ValueError):
                summarize(io.StringIO(updated))
