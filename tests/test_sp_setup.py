"""Synthetic minute paths for the frozen SPY rules. No archive or broker required."""

import unittest
from importlib.util import find_spec
from io import StringIO

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant.sp_setup import (
        Attempt,
        attempts,
        clock,
        context,
        decisions,
        full_sessions,
        read_bars,
    )
    from quant.sp_stats import describe
    from quant.sp_study import drift_adjusted, evaluate_period, event_record, spy_cash, stale_wick


def flat():
    return np.tile([100, 100.5, 99.5, 100, 1000], (390, 1))


def setup(i=0, push=1, retest=1):
    """Breach by exactly a cent, then wait the specified number of minutes at each step."""
    bars = flat()
    j, k = i + push, i + push + retest
    bars[i] = [99.5, 99.8, 99.49, 99.6, 1000]
    bars[i + 1 : j] = [99.65, 99.82, 99.6, 99.8, 1000]
    bars[j] = [99.75, 100.1, 99.7, 100, 1500]
    bars[j + 1 : k] = [100, 100.1, 99.9, 100, 1000]
    bars[k] = [99.97, 100.2, 99.8, 100.02, 1000]
    return bars


def mirror(bars):
    reverse = bars.copy()
    reverse[:, :4] = 200 - bars[:, [0, 2, 1, 3]]
    return reverse


@unittest.skipUnless(RESEARCH, "requires the research extra")
class Setup(unittest.TestCase):
    def setUp(self):
        self.history = [flat() for _ in range(20)]
        self.ctx = context(self.history)

    def test_unordered_archive_quarantines_both_duplicates_and_bad_minutes(self):
        data = StringIO(
            "timestamp,open,high,low,close,volume\n"
            "2023-11-27 09:32:00,100,101,99,100,1000\n"
            "2023-11-27 09:31:00,100,101,99,100,1000\n"
            "2023-11-27 09:30:00,100,101,99,100,1000\n"
            "2023-11-27 09:31:00,100,101,99,100,1000\n"
            "2023-11-24 09:30:00,100,101,99,100,1000\n"  # Short day.
            "2023-11-22 09:31:00,100,101,99,102,1000\n"
            "2023-11-22 09:30:00,100,101,99,100,1000\n"
            "2023-11-22 09:32:00,100,101,99,100,1000.5\n"
        )
        days, audit = read_bars(data, "2023-11-22", "2023-11-28")
        self.assertEqual(list(days), ["2023-11-22", "2023-11-27", "2023-11-28"])
        self.assertEqual([len(d) for d in days.values()], [1, 1, 0])
        self.assertEqual(audit["incomplete"], dict(zip(days, [1, 1, 0])))
        self.assertEqual((audit["duplicate_rows"], audit["invalid_rows"]), (2, 2))

    def test_history_is_exactly_twenty_consecutive_full_sessions(self):
        self.assertIsNone(context(self.history[1:]))
        self.assertIsNone(context(self.history + [flat()[:389], flat()]))
        self.history[0][10, 1] = 120
        ctx = context([flat()[:389], *self.history])
        self.assertEqual((ctx.high, ctx.low), (100.5, 99.5))
        self.assertEqual(ctx.volumes.shape, (20, 390))

    def test_latest_permitted_sweep_push_and_retest_mirror_for_shorts(self):
        path = setup(i=375, push=3, retest=5)
        for side, bars in [(1, path), (-1, mirror(path))]:
            with self.subTest(side=side):
                self.assertFalse(attempts(bars[:375], self.ctx))
                self.assertFalse(list(decisions(attempts(bars[:383], self.ctx))))
                (trade,) = decisions(attempts(bars[:384], self.ctx))
                event, entry, exit_at = trade
                self.assertEqual(
                    (event.side, event.sweep, event.push, event.retest), (side, 375, 378, 383)
                )
                self.assertEqual((clock(entry), clock(exit_at)), ("15:55", "15:58"))
                self.assertEqual([trade], list(decisions(attempts(bars, self.ctx))))
                self.assertEqual([(event, 386, 389)], list(decisions([event], delay=2)))
        self.assertEqual(attempts(setup(i=376), self.ctx), [])

    def test_cent_threshold_first_touch_and_no_rearming(self):
        bars = setup(i=3)
        bars[0, 2] = 99.4901
        self.assertEqual(attempts(bars, self.ctx)[0].sweep, 3)
        # Each path has another valid pattern later. The first attempt consumes the level.
        for minute, column, value, failure in [
            (0, 0, 99.49, "failed_reclaim"),
            (0, 3, 99.5, "failed_reclaim"),
            (1, 0, 100, "wrong_direction"),
            (1, 2, 99.4899, "invalidated"),
            (2, 2, 99.4899, "invalidated"),
            (2, 0, 99.8, "failed_retest"),
            (2, 3, 99.8, "failed_retest"),
        ]:
            with self.subTest(minute=minute, column=column, failure=failure):
                bars[:3] = setup()[:3]
                bars[minute, column] = value
                (event,) = attempts(bars, self.ctx)
                self.assertEqual((event.sweep, event.state), (0, failure))
                self.assertIsNone(event.signal())
        for bars, expected in [
            (setup(push=4), "push_expired"),
            (setup(retest=6), "retest_expired"),
        ]:
            self.assertEqual(attempts(bars, self.ctx)[0].state, expected)

    def test_same_clock_ties_count_and_a_later_stronger_push_cannot_replace_the_first(self):
        for n, prev in enumerate(self.history, 1):
            prev[:, 4] = 5000
            prev[1, 4] = 100 * n
        ctx = context(self.history)
        bars = setup(retest=2)
        bars[2] = [99.95, 100.1, 99.9, 100.08, 10000]
        (strong,) = attempts(bars, ctx)
        self.assertEqual((strong.rank, strong.signal()), (0.75, 3))
        bars[1, 4] = 1499
        (weak,) = attempts(bars, ctx)
        self.assertEqual((weak.rank, weak.signal("push"), weak.signal("retest")), (0.7, 1, 3))
        self.assertIsNone(weak.signal("volume"))
        self.assertIsNone(weak.signal())

    def test_completed_half_hour_levels_and_pending_confirmations_cross_block_end(self):
        bars = setup(i=59, push=3, retest=5)
        bars[0, 2] = 99.4
        self.assertFalse(attempts(bars, self.ctx, "opening"))
        self.assertFalse(attempts(bars, self.ctx, "block"))
        bars[0, 2] = 99.5
        for family in ("opening", "block"):
            events = attempts(bars, self.ctx, family)
            (trade,) = decisions(events)
            self.assertEqual((trade[0].sweep, trade[0].retest, *trade[1:]), (59, 67, 69, 72))
        later = setup(i=60)
        later[0, 2] = 99.4
        self.assertFalse(attempts(later, self.ctx, "opening"))
        (refreshed,) = attempts(later, self.ctx, "block")
        self.assertEqual((refreshed.sweep, refreshed.price), (60, 99.5))

    def test_earliest_confirmation_wins_and_opposite_ties_cancel(self):
        def signal(t, side=1):
            return Attempt("prior", side, 99.5, 99.8, t - 2, 99.49, True, t - 1, 1.0, t)

        first, next_free = signal(10), signal(14, -1)
        events = [signal(13), next_free, signal(11), first]
        self.assertEqual(list(decisions(events)), [(first, 12, 15), (next_free, 16, 19)])
        self.assertFalse(list(decisions([first, signal(10, -1)])))
        self.assertFalse(list(decisions([signal(385)])))


@unittest.skipUnless(RESEARCH, "requires the research extra")
class Study(unittest.TestCase):
    day = "2023-01-03"

    def setUp(self):
        dates = full_sessions("2022-11-01", "2022-12-31")[-20:]
        self.days = {d: flat() for d in dates}

    def study(self, bars):
        return evaluate_period(self.days | {self.day: bars}, self.day, self.day)

    def test_dual_breach_consumes_both_attempts_but_only_appears_in_audit(self):
        bars = setup(i=1)
        bars[0, 1:3] = [100.51, 99.49]
        result = self.study(bars)
        self.assertEqual([e["state"] for e in result["events"]], ["dual_breach"] * 2)
        self.assertEqual(result["counts"].get("breach", 0), 0)
        self.assertFalse(result["rows"])
        self.assertFalse(any(result["ledgers"].values()))

    def test_wick_cutoff_is_strict_and_stops_at_each_signal(self):
        bars = flat()[:1]
        bars[0, 1:3] = [101, 99]
        self.assertFalse(stale_wick(bars))
        bars[0, 1] = 101.0001
        self.assertTrue(stale_wick(bars))
        self.assertTrue(stale_wick(mirror(bars)))
        bars = setup()
        bars[3, 2] = 90  # During the delay. Cannot invalidate, or change the wick diagnostic.
        ledgers = self.study(bars)["ledgers"]
        for variant, entry in [
            ("breach", 2),
            ("reclaim", 2),
            ("push", 3),
            ("volume", 3),
            ("prior", 4),
            ("stress", 4),
            ("retest", 4),
            ("delay", 5),
        ]:
            with self.subTest(variant=variant):
                (fill,) = ledgers[variant]
                self.assertEqual((fill["enter_minute"], fill["exit_minute"]), (entry, entry + 3))
                self.assertFalse(fill["wick_warning"])
        self.assertEqual(ledgers["stress"][0]["net"], ledgers["prior"][0]["net"] - 2)
        bars[2, 1] = 102
        ledgers = self.study(bars)["ledgers"]
        self.assertTrue(ledgers["prior"][0]["wick_warning"])
        self.assertFalse(ledgers["push"][0]["wick_warning"])
        self.days[max(self.days)][389, 1] = 102
        self.assertTrue(self.study(setup())["ledgers"]["prior"][0]["wick_warning"])

    def test_sub_cent_opens_and_sale_fees_in_each_direction(self):
        long = spy_cash(100.0123, 106.0199, 1)
        short = spy_cash(100.0123, 106.0199, -1)
        self.assertEqual((long["entry"], long["exit"]), (100.0223, 106.0099))
        self.assertEqual((short["entry"], short["exit"]), (100.0023, 106.0299))
        self.assertEqual((long["gross"], long["fees"], long["net"]), (600.76, 2.24, 596.52))
        self.assertEqual((short["gross"], short["fees"], short["net"]), (-600.76, 2.23, -604.99))

    def test_missing_fill_or_exit_and_no_history_days_stay_on_calendar(self):
        for n in (4, 7):
            with self.subTest(prefix=n):
                days = self.days | {self.day: setup()[:n], "2023-01-04": setup()}
                study = evaluate_period(days, self.day, "2023-01-04")
                self.assertEqual(study["daily"], {self.day: 0, "2023-01-04": 0})
                self.assertEqual(study["no_history"], 1)
                self.assertEqual(study["missing"]["prior"], 1)
                self.assertFalse(study["ledgers"]["prior"])
                self.assertFalse(study["rows"])

    def test_landmark_predictors_are_frozen_through_breach_plus_eight(self):
        ctx = context(list(self.days.values()))
        bars = setup(i=10, push=3, retest=5)
        (event,) = attempts(bars[:19], ctx)
        self.assertEqual(event.retest, 18)
        self.assertIsNone(event_record(self.day, bars[:23], event, ctx))
        frozen = event_record(self.day, bars, event, ctx)
        bars[19] = [100, 102, 98, 99, 999999]
        bars[23, 0] = 100.25
        (row,) = self.study(bars)["rows"]
        self.assertAlmostEqual(row.pop("return_bps"), 25)
        self.assertEqual(frozen.pop("return_bps"), 0)
        self.assertEqual(row, frozen)

    def test_ex_post_drift_uses_other_complete_pairs_in_same_month_and_side(self):
        bars = mirror(setup())
        bars[7, 0] = 99.5
        days = {
            self.day: bars,
            "2023-01-04": flat(),
            "2023-01-05": flat(),
            "2023-01-06": flat()[:7],
            "2023-02-01": flat(),
        }
        days["2023-01-04"][7, 0] = 100.25
        days["2023-01-05"][7, 0] = 100.5
        trades = self.study(bars)["ledgers"]["prior"]
        daily = dict.fromkeys(days, 0.0)
        daily[self.day] = trades[0]["net"]
        paired, missing = drift_adjusted(days, daily, trades)
        self.assertEqual((trades[0]["drift"], missing), (-37.5, 0))
        self.assertEqual(paired[self.day], daily[self.day] + 37.5)
        result = describe(daily, trades, paired, 0, missing, {})
        self.assertEqual((result["n_days"], result["active_days"]), (5, 1))
        self.assertEqual(result["paired_mean_daily"], paired[self.day] / 5)
        self.assertEqual(result["status"], "Inconclusive")
        _, missing = drift_adjusted(days, {self.day: daily[self.day]}, trades)
        self.assertEqual(missing, 1)
