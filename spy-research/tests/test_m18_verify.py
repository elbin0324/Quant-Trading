"""Exact small examples for the V18 offline checks."""

import itertools
import unittest
from collections import defaultdict

from quant import m18_verify as v


class Maker(unittest.TestCase):
    def test_proposal_does_not_choose_on_the_open(self):
        r = dict(prior_n=30, low=100, high=105, close=101, open=101, window_n=5, exit=101)
        self.assertEqual(v.disposition(r), ("ok", 1, 100))
        self.assertEqual(v.disposition(dict(r, open=100.5)), ("crossed", 1, 100))
        self.assertEqual(v.disposition(dict(r, close=102.5)), ("tie", None, None))
        self.assertEqual(v.disposition(dict(r, window_n=4)), ("window_gap", 1, 100))

    def test_touch_first_minute_and_later_crossing(self):
        for side in (-1, 1):
            before = 100 + side * 0.25
            through = 100 - side * 0.25
            self.assertEqual(v.fill(side, 100, through, before, False), "must")
            self.assertEqual(v.fill(side, 100, through, before, True), "may")
            self.assertEqual(v.fill(side, 100, 100, before, True), "may")
            self.assertEqual(v.fill(side, 100, before, before, True), "none")
            self.assertEqual(v.fill(side, 100, 100, through, True), "must")

    def test_bounds_enumerate_all_queue_assignments(self):
        rows = [
            dict(real_now=k, real_gross=g)
            for k, g in (("must", -5), ("may", 10), ("may", -2.5), ("none", 1000))
        ]
        bounds = v.envelope(rows, "now", "real", 247)
        feasible = [
            (-747 + i * 753 - j * 497) / 100 for i, j in itertools.product((0, 1), repeat=2)
        ]
        self.assertEqual(bounds["bounds"], [min(feasible), max(feasible)])
        self.assertEqual(bounds["selection_upper"], max(feasible[0], feasible[-1]))

    def test_displaced_immediate_payment(self):
        rows = [
            dict(side=1, level=100, open=101, exit=102, real_now="none"),
            dict(side=-1, level=100, open=99, exit=98, real_now="must"),
        ]
        result = v.attribution(rows, "now", 247, 372, "must")
        self.assertEqual(result["passive_net"], 7.53)
        self.assertEqual(result["miss_effect"], -1.28)
        self.assertEqual(result["price_improvement"], 5)
        self.assertEqual(result["cost_saving"], 1.25)
        self.assertEqual(result["delta"], 4.97)


class Basis(unittest.TestCase):
    def test_gaps_and_restarted_signs(self):
        b = {1: 2, 2: 1, 3: 0, 4: 1, 5: -1, 6: -2, 7: None, 8: -2, 10: 3}
        self.assertEqual(list(v.runs(b)), [[1, 2], [4], [5, 6], [8], [10]])
        for a, lag, state in [
            (1, 1, "persistent"),
            (1, 3, "reset"),
            (5, 3, "interrupted"),
            (2, 1, "other"),
            (8, 1, "no_es"),
            (5, 2, "no_mes"),
        ]:
            self.assertEqual(v.forward(b, a, lag), state)
        self.assertEqual(v.forward({82800: 1}, 82800, 6), "outside")

    def test_exact_endpoints_and_signed_residual(self):
        b = {100: 0, 106: 1, 700: -1}
        r = dict(
            s=100,
            d=-1,
            delay=6,
            fee=3.72,
            entry_s=106,
            exit_s=700,
            entry_status="paired",
            exit_status="paired",
            entry_basis_ticks=1,
            exit_basis_ticks=-1,
            es_move_ticks=-5,
            mes_move_ticks=-3,
            es_gross=6.25,
            mes_gross=3.75,
            basis_gross=-2.5,
            basis_ceiling=2.5,
            net_ceiling=-1.22,
        )
        v.contact(r, b)
        with self.assertRaisesRegex(ValueError, "common plus residual"):
            v.contact(dict(r, mes_gross=6.25), b)
        with self.assertRaisesRegex(ValueError, "pilot endpoints"):
            v.contact(r, {100: 0, 106: 1, 701: -1})

    def test_retaining_one_best_print_per_run(self):
        fees = {
            "1.22": dict(positive=2, surplus=2.56, dates=1, in_band=1),
            "3.72": dict(positive=1, surplus=0.03, dates=1, in_band=1),
            "6.22": dict(positive=0, surplus=0, dates=0, in_band=0),
        }
        v.payments(dict(eligible=2, gross=5, fees=fees), [[1, 3], []])


class Hold(unittest.TestCase):
    def test_calendar_overlap_not_realized_holding_time(self):
        a = ("2026-03-10", 200, 1)
        b = ("2026-03-10", 799, 1)
        c = ("2026-03-10", 800, -1)
        d = ("2026-03-11", 195, -1)
        self.assertEqual(v.reserved([b, c, d, a]), {a, c, d})

    def test_adjacent_clock_and_signed_return(self):
        r = dict(
            s=200,
            d=-1,
            delay=6,
            entry_s=206,
            entry_ticks=2,
            fixed_s=805,
            fixed_ticks=-1,
            fixed_gross=3.75,
            fixed_reason="time",
        )
        v.gross_check(r, "fixed")
        with self.assertRaisesRegex(ValueError, "hold deadline"):
            v.gross_check(dict(r, fixed_s=799), "fixed")
        with self.assertRaisesRegex(ValueError, "hold leg gross"):
            v.gross_check(dict(r, d=1), "fixed")
        with self.assertRaisesRegex(ValueError, "unpriced"):
            v.gross_check(dict(r, fixed_reason="missing"), "fixed")


class Risk(unittest.TestCase):
    def test_unobserved_seconds_and_shared_marks(self):
        r = dict(
            date="2026-03-23",
            d=-1,
            entry_ticks=0,
            entry_s=100,
            early_ticks=1,
            early_s=104,
            early_mae_s=103,
            early_mae_ticks=3,
            early_marks=4,
            fixed_ticks=-4,
            fixed_s=110,
            fixed_mae_s=103,
            fixed_mae_ticks=3,
            fixed_marks=5,
        )
        observed = {100, 101, 103, 104, 110}
        marks = defaultdict(dict)
        v.risk_marks(r, observed, marks, 5000)
        self.assertEqual(marks[r["date"]][103], 20003)
        with self.assertRaisesRegex(ValueError, "observed ES marks"):
            v.risk_marks(dict(r, early_marks=5), observed, marks, 5000)
        with self.assertRaisesRegex(ValueError, "adverse observation price"):
            v.risk_marks(dict(r, fixed_mae_ticks=4), observed, marks, 5000)

    def test_open_loss_respects_prior_profit(self):
        values = [
            dict(date="A", entry_s=1, early_s=1, early_gross=100, early_marks=1, early_mae_ticks=0),
            dict(
                date="A", entry_s=2, early_s=3, early_gross=-125, early_marks=2, early_mae_ticks=100
            ),
        ]
        expected = dict(
            n=2,
            marks=3,
            absent=0,
            partial=0,
            over=1,
            recovered=0,
            recovered_net=0,
            over_net=-128.72,
            worst_net=-128.72,
            net=-32.44,
            worst_mae=128.72,
            excess=8.72,
            daily={"A": dict(net=-32.44, deficit=32.44)},
            worst_session=32.44,
            sessions_over=0,
            daily_mean=-32.44,
            daily_ci=[-32.44, -32.44],
        )
        v.risk_summary(expected, values, ["A"], "early", 372, True)


class OtherDates(unittest.TestCase):
    def test_barrier_geometry_and_late_crossing(self):
        r = dict(
            s=60000,
            d=1,
            delay=6,
            quality="aligned",
            origin_s=59000,
            pivot_s=59500,
            turn_s=59900,
            excursion_ticks=20,
            offset_ticks=-1,
            trigger_s=60010,
            rule=-1,
            trigger_ticks=-9,
            entry_s=60006,
            entry_ticks=1,
            early_s=60016,
            early_ticks=-10,
            early_reason="time",
            fixed_s=60600,
            fixed_ticks=0,
            fixed_reason="time",
            kind="stop",
            early_gross=-13.75,
            fixed_gross=-1.25,
        )
        v.repeat_leg(r)
        with self.assertRaisesRegex(ValueError, "first crossing"):
            v.repeat_leg(dict(r, trigger_ticks=-8))
        with self.assertRaisesRegex(ValueError, "exit classification"):
            v.repeat_leg(dict(r, trigger_s=60594))


if __name__ == "__main__":
    unittest.main()
