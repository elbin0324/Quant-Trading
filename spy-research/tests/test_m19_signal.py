"""Synthetic V19 watches. The detector has already frozen each original contact."""

import unittest
from dataclasses import replace

from quant.m19 import Frame, Signal, Watch
from quant.m19_signal import decide

WATCH = Watch("2026-03-26", 100, 1, 1000, 8)


def path(prices, quote=(994, 995), start=100):
    rows = [Frame(start + i, p) for i, p in enumerate(prices)]
    rows[-1] = replace(rows[-1], bid=quote[0], ask=quote[1])
    return rows


def mirror(rows):
    return [
        Frame(
            r.s,
            2000 - r.es if r.es is not None else None,
            bid=2000 - r.ask if r.ask is not None else None,
            ask=2000 - r.bid if r.bid is not None else None,
        )
        for r in rows
    ]


class Reclaim(unittest.TestCase):
    def test_extreme_and_confirmation_are_symmetric(self):
        prices = [999, 991, 988, 993, 994]
        for bid in (993, 994, 996):
            rows = [Frame(99), *path(prices, (bid, bid + 1))]
            signal = Signal("ready", 101, 104, 987, bid >= 994)
            self.assertEqual(decide(WATCH, rows), signal)
            self.assertEqual(decide(replace(WATCH, d=-1), mirror(rows)), replace(signal, stop=1013))

    def test_contact_and_the_first_crossing(self):
        self.assertEqual(decide(WATCH, path([999, 1008])), Signal("favorable"))
        self.assertEqual(decide(WATCH, path([999, 1009, 992, 994])), Signal("favorable"))
        self.assertEqual(
            decide(WATCH, path([993, 992, 993, 994])), Signal("ready", 101, 103, 991, True)
        )
        for price in (991, 992, 1008, 1009):
            with self.assertRaisesRegex(ValueError, "open"):
                decide(WATCH, path([price]))

    def test_quarter_width_rounds_up_and_ignores_earlier_missing_books(self):
        rows = path([999, 991, 993, 994])
        self.assertEqual(decide(replace(WATCH, b=9), rows), Signal("ready", 101, 103, 990, True))

    def test_stop_and_target_geometry_never_retry(self):
        for es, book, status in [
            (1000, (994, 995), "overshoot"),
            (1001, (995, 996), "overshoot"),
            (994, (991, 992), "unsafe"),
            (994, (990, 994), "unsafe"),
            (994, (994, 998), "room"),
            (994, (None, None), "missing"),
        ]:
            rows = path([999, 992, es], book) + [Frame(103, 995, bid=995, ask=996)]
            rejected = Signal(status, 101, 102)
            self.assertEqual(decide(WATCH, rows), rejected)
            self.assertEqual(decide(replace(WATCH, d=-1), mirror(rows)), rejected)
        # Strictly safe on the bid and exactly three ticks to target on the ask.
        self.assertEqual(
            decide(WATCH, path([999, 992, 994], (992, 997))),
            Signal("ready", 101, 102, 991, False),
        )

    def test_quote_geometry_at_exact_reclaim(self):
        # If the liquidation quote has just reached recovery, only B-z-spread
        # ticks remain. A one-tick book needs at least B=6 to confirm.
        for b in range(1, 80):
            a = WATCH.pivot - b
            z = -(-b // 4)
            recover = a + z
            for spread in range(1, 15):
                rows = path([WATCH.pivot, a, recover], (recover, recover + spread))
                for d in (1, -1):
                    watch = replace(WATCH, b=b, d=d)
                    tape = rows if d == 1 else mirror(rows)
                    result = decide(watch, tape)
                    self.assertEqual(result.confirmed, b - z - spread >= 3)
                    self.assertEqual(result, decide(watch, tape + [Frame(103)]))

    def test_no_use_of_future_marks_or_capture_length(self):
        prefix = path([999, 992, 994], (993, 995))
        expected = Signal("ready", 101, 102, 991, False)
        self.assertEqual(decide(WATCH, prefix), expected)
        # The next quote would confirm. Its presence cannot revise the decision.
        future = [Frame(103, 994, bid=994, ask=995), Frame(104, -1)]
        self.assertEqual(decide(WATCH, prefix + future), expected)

    def test_last_eligible_second_and_censoring(self):
        rows = path([999, 992] + [993] * 573 + [994])
        self.assertEqual(decide(WATCH, rows), Signal("ready", 101, 675, 991, True))
        self.assertEqual(decide(WATCH, rows[:-1]), Signal("missing", 101))
        late = path([999, 992] + [993] * 574 + [994])
        self.assertEqual(decide(WATCH, late), Signal("expired", 101))
        self.assertEqual(decide(WATCH, path([999] * 576)), Signal("expired"))

    def test_es_gap_ends_a_watch(self):
        for rows in ([], [Frame(101, 999)], [Frame(99, 999)], path([None, 992, 994])):
            self.assertEqual(decide(WATCH, rows), Signal("missing"))
        rows = path([999, 992, None, 994])
        self.assertEqual(decide(WATCH, rows), Signal("missing", 101))
        self.assertEqual(decide(WATCH, rows[:2] + rows[3:]), Signal("missing", 101))

    def test_reject_malformed_input(self):
        for changes in (
            {"day": "20260326"},
            {"s": 0},
            {"s": 82_200},
            {"d": 0},
            {"d": True},
            {"pivot": 8},
            {"b": 0},
            {"b": 8.0},
        ):
            with self.assertRaises(ValueError):
                decide(replace(WATCH, **changes), [])
        for rows in (
            [Frame(100, 999), Frame(100, 992)],
            [Frame(0, 999)],
            [Frame(100, 999.0)],
            path([999, 992, 994], (994, None)),
            path([999, 992, 994], (994, 994)),
            path([999, 992, 994], (995, 994)),
            path([999, 992, 994], (994, 995.0)),
        ):
            with self.assertRaises(ValueError):
                decide(WATCH, rows)
