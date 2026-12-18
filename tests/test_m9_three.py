"""Mark and settle a common entry with three independently timed contract exits."""

from importlib.util import find_spec
from itertools import permutations
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m9_exit import replay
    from quant.m9_runner import alternatives
    from quant.m9_three import combine, realized_drawdown


def prices(moves, *, side=1, delay=6, times=None):
    row = SimpleNamespace(
        date="2025-01-02",
        s=0,
        trigger=0,
        trigger_mark=5000,
        lo=4999.5,
        hi=5000.5,
        atr=1,
        z_pts=6,
        side=side,
    )
    t = np.arange(len(moves)) * 3 if times is None else np.array(times)
    p = 5000 + side * np.array(moves, dtype=float)
    fee = 372 if delay == 6 else 622
    plans = replay(t, p, row, delay)
    first, runner = plans["scalp"], plans["runner"]
    more = alternatives(t, p, row, first, runner, delay, fee)
    return t, p, row, dict(first=first, **more), fee


def draw(*positions):
    rows = SimpleNamespace(itertuples=lambda: (SimpleNamespace(**x) for x in positions))
    return realized_drawdown(rows)


MOVES = [0, 0, 0, 3, 4, 6, 5, 4, 3, 0.75, -5, -6]


@skipUnless(RESEARCH, "research dependencies")
class ThreeContracts(TestCase):
    def test_three_distinct_exits_in_any_input_order(self):
        for side in (-1, 1):
            t, p, row, paths, fee = prices(MOVES, side=side)
            legs = [paths[k] for k in ("first", "trail", "hold")]
            for order in permutations(legs):
                x = combine(t, p, row, order, fee)
                self.assertEqual((x["first_s"], x["second_s"], x["exit_s"]), (12, 24, 33))
                self.assertEqual(
                    (x["first_reason"], x["second_reason"], x["last_reason"]),
                    ("target", "trail", "stop"),
                )
                self.assertEqual((x["risk"], x["cost"], x["pts"]), (71.16, 11.16, 4))
                self.assertEqual((x["gross"], x["net"]), (5, -6.16))
                self.assertEqual(
                    (x["first_net"], x["second_net"], x["last_net"]), (16.28, 11.28, -33.72)
                )
                self.assertEqual((x["low"], x["high"], x["intra_drawdown"]), (0, 80, 75))
                self.assertEqual(draw(x), 33.72)

    def test_one_or_two_distinct_exit_marks_and_identical_instructions(self):
        t, p, r, paths, fee = prices(MOVES)
        target, runner, lock = paths["first"], paths["hold"], paths["lock"]
        for legs, marks, gross, high, dd in (
            ([target] * 3, (12, 12, 12), 60, 60, 0),
            ([runner] * 3, (33, 33, 33), -90, 90, 180),
            ([target, target, runner], (12, 12, 33), 10, 70, 60),
            ([target, runner, runner], (12, 33, 33), -40, 80, 120),
        ):
            x = combine(t, p, r, legs, fee)
            self.assertEqual((x["first_s"], x["second_s"], x["exit_s"]), marks)
            self.assertEqual((x["gross"], x["high"], x["intra_drawdown"]), (gross, high, dd))
        x = combine(t, p, r, [target, lock, lock], fee)
        self.assertEqual((x["reason"], x["last_reason"]), ("lock", "lock"))
        self.assertEqual(draw(x), 57.44)

    def test_stress_latency_and_signed_gross(self):
        t, p, r, paths, fee = prices([0, 0, 0, 0, 0, 3, 4, -1, -5, 2, 4], delay=12, side=-1)
        x = combine(t, p, r, [paths[k] for k in ("first", "close", "hold")], fee)
        self.assertEqual((x["first_s"], x["second_s"], x["exit_s"]), (21, 27, 30))
        self.assertEqual((x["gross"], x["net"], x["cost"], x["risk"]), (25, 6.34, 18.66, 78.66))
        self.assertEqual((x["low"], x["high"], x["intra_drawdown"]), (-55, 60, 115))
        self.assertEqual(draw(x), 11.22)

    def test_interruption_cancellation_and_one_unpriced_runner(self):
        t, p, r, legs, fee = prices([0, 0])
        x = combine(t, p, r, [legs["hold"]] * 3, fee)
        self.assertEqual((x["reason"], x["net"], x["cost"]), ("cancel", 0, 0))
        t, p, r, legs, fee = prices([0, 0, 0, 3, 4])
        x = combine(t, p, r, [legs["first"], legs["hold"], legs["first"]], fee)
        self.assertEqual((x["reason"], x["gross"], x["net"]), ("unresolved", None, None))
        self.assertEqual((x["first_s"], x["second_s"], x["exit_s"]), (12, 12, 82800))
        t, p, r, legs, fee = prices([0, 0, 0, 3, 4, -10], times=[0, 3, 6, 9, 12, 25])
        x = combine(t, p, r, [legs[k] for k in ("first", "close", "hold")], fee)
        self.assertEqual((x["reason"], x["exit_s"], x["net"]), ("gap", 25, -91.16))
        self.assertEqual((x["high"], x["low"], x["intra_drawdown"]), (60, -80, 140))

    def test_reject_mixed_widths_entries_and_extra_fills(self):
        t, p, r, legs, fee = prices(MOVES)
        a, b = legs["first"], legs["hold"]
        for wrong in (
            [a, b],
            [a, b, b, b],
            [a, b, dict(b, entry_s=3)],
            [a, b, dict(b, entry=5001)],
            [a, b, dict(b, stop_pts=6)],
            [a, b, dict(b, reason="cancel")],
            [a, b, dict(b, gross=0)],
            [a, b, dict(b, exit_s=32)],
            [a, b, dict(b, exit=5000)],
            [a, b, dict(a, reason="gap")],
        ):
            with self.assertRaises(ValueError):
                combine(t, p, r, wrong, fee)
        with self.assertRaises(ValueError):
            combine(t, p, r, [a, a, b], 3.72)

    def test_drawdown_groups_tied_settlements_and_checks_cents(self):
        # Different signs at a common time deliberately exercise the grouping
        # in isolation. The tape-based combine produces identical gains on ties.
        a = dict(
            first_s=10, second_s=10, exit_s=20, first_net=20, second_net=-10, last_net=-4, net=6
        )
        b = dict(
            first_s=30, second_s=40, exit_s=40, first_net=-5, second_net=-10, last_net=10, net=-5
        )
        self.assertEqual(draw(), 0)
        self.assertEqual(draw(a, b), 9)
        with self.assertRaises(ValueError):
            draw(dict(a, net=6.01), dict(b, net=-5.01))
        with self.assertRaises(ValueError):
            draw(dict(b, first_s=55))

    def test_combined_path_matches_individual_contract_marks(self):
        rng = np.random.default_rng(932)
        for n in range(80):
            t = np.cumsum(rng.integers(1, 9, size=1400))
            t -= t[0]
            moves = np.cumsum(rng.integers(-4, 5, size=len(t))) * 0.25
            moves -= moves[0]
            t, p, r, paths, fee = prices(
                moves, side=(-1) ** n, delay=6 if n % 4 < 2 else 12, times=t
            )
            names = rng.choice(list(paths), size=3)
            legs = [paths[k] for k in names]
            x = combine(t, p, r, legs, fee)
            marks = []
            for stamp, mark in zip(t, p, strict=True):
                if x["entry_s"] <= stamp <= x["exit_s"]:
                    value = 0
                    for leg in legs:
                        price = mark if stamp < leg["exit_s"] else leg["exit"]
                        value += (price - leg["entry"]) * r.side * 5
                    marks.append(value)
            peak = dd = 0
            for value in marks:
                peak = max(peak, value)
                dd = max(dd, peak - value)
            self.assertEqual(
                (x["low"], x["high"], x["gross"], x["intra_drawdown"]),
                (min(marks), max(marks), marks[-1], dd),
            )
