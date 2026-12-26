import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.bars import Bar, read_days, simulate_day
from quant.model import Settings, Trade

HEADER = "timestamp,open,high,low,close,volume"
OPEN = datetime(2026, 10, 30, 13, 30, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def rows(day):
    start = datetime.fromisoformat(day + " 09:30:00")
    return [f"{start + i * MINUTE},100.25,101,100,100.50,10" for i in range(390)]


class BarFiles(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "bars.csv"

    def write(self, records):
        self.path.write_bytes(("\r\n".join(records) + "\r\n").encode())

    def test_inclusive_dates_header_optional_weekdays_and_dst(self):
        friday, monday = date(2026, 10, 30), date(2026, 11, 2)
        records = (
            rows("2026-10-29")
            + ["2026-10-30 09:29:00,1,1,1,1,1"]
            + rows("2026-10-30")
            + ["2026-10-30 16:00:00,1,1,1,1,1"]
            + rows("2026-10-31")
            + rows("2026-11-02")
            + rows("2026-11-03")
        )
        for header in ([], [HEADER]):
            with self.subTest(header=header):
                self.write(header + records)
                days = read_days(self.path, friday, monday)
                self.assertEqual(list(days), [friday, monday])
                self.assertEqual(days[friday][0], Bar(OPEN, 401, 404, 400, 402))
                self.assertEqual(days[friday][-1].ts, OPEN + 389 * MINUTE)
                self.assertEqual(days[monday][0].ts, datetime(2026, 11, 2, 14, 30, tzinfo=UTC))
                self.assertIs(days[monday][0].ts.tzinfo, UTC)

    def test_missing_middle_minute_absent_day_and_short_session(self):
        partial = rows("2026-11-03")
        partial.pop(150)
        self.write(rows("2026-11-02") + partial + rows("2026-11-05")[:210])
        with self.assertWarnsRegex(RuntimeWarning, r"389/390.*11-04 \(0/390.*210/390"):
            days = read_days(self.path, date(2026, 11, 2), date(2026, 11, 5))
        self.assertEqual(list(days), [date(2026, 11, 2)])

    def test_bad_rows_are_fatal_even_outside_requested_dates(self):
        valid = "2026-10-30 09:30:00,1,2,1,1,1"
        for row in (
            valid,
            valid.replace("09:30", "09:29"),
            valid.replace(":00,", ":01,"),
            "2026-11-01 01:45:00,1,1,1,1,1",
            "2027-03-14 02:30:00,1,1,1,1,1",
            "2026-10-30 09:31:00+00:00,1,1,1,1,1",
            *(
                "2026-10-30 09:31:00," + fields
                for fields in (
                    "1,1,1,1",
                    "1,2,1,1,0",
                    "1,2,1,1,1.0",
                    "1,2,1,1,-1",
                    "1,2,1,1,1,1",
                    "0,2,0,1,1",
                    "1,2,1,3,1",
                    "1,2,2,2,1",
                    "1,NaN,1,1,1",
                    "1,2.01,1,1,1",
                    "1,2,1,1.250000000000000001,1",
                )
            ),
        ):
            self.write([HEADER, valid, row])
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "bars.csv:3:"):
                read_days(self.path, date(2026, 11, 2), date(2026, 11, 2))

    def test_empty_file_reversed_range_and_bad_in_memory_bars(self):
        self.write([HEADER])
        with self.assertRaisesRegex(ValueError, "no bars"):
            read_days(self.path, OPEN.date(), OPEN.date())
        with self.assertRaisesRegex(ValueError, "start"):
            read_days(self.path, date(2026, 11, 1), OPEN.date())
        for stamp, price in (
            (OPEN.replace(tzinfo=None), 1),
            (OPEN.replace(second=1), 1),
            (OPEN, 1.0),
            (OPEN, True),
        ):
            with self.assertRaises(ValueError):
                Bar(stamp, price, 1, 1, 1)


class Simulation(unittest.TestCase):
    def setUp(self):
        self.bars = [Bar(OPEN + i * MINUTE, 10000, 10000, 10000, 10000) for i in range(390)]
        self.settings = Settings(stop_ticks=6, target_ticks=10)

    def replay(self, schedule, settings=None, **kwargs):
        seen = []

        class Script:
            def update(self, close):
                seen.append(close)
                return schedule.get(len(seen) - 1, 0)

        result = simulate_day(self.bars, settings or self.settings, signal_factory=Script, **kwargs)
        self.assertEqual(seen, [b.close for b in self.bars])
        return result

    def test_default_signal_resets_and_timeout_ignores_later_extremes(self):
        # Fifteen equal closes, a spike, then a four-tick reversal.
        for i, price in ((15, 10016), (16, 10012), (17, 9990)):
            self.bars[i] = Bar(self.bars[i].ts, price, price, price, price)
        self.bars[20] = replace(self.bars[20], high=10100, low=9900)
        entry_ts = OPEN + 17 * MINUTE
        expected = Trade(entry_ts, entry_ts, OPEN + 20 * MINUTE, -1, 9988, 10002, "timeout", 122)
        for _ in range(2):
            self.assertEqual(simulate_day(self.bars, Settings(max_trades=1)), [expected])
        self.assertEqual(expected.net_cents, -822)

    def test_same_bar_hits_both_directions_and_cost_on_every_fill(self):
        self.bars[1] = replace(self.bars[1], high=10012, low=9988)
        for side in (1, -1):
            for stop_first, reason, movement, net in (
                (True, "stop", -6, -522),
                (False, "target", 10, 278),
            ):
                with self.subTest(side=side, stop_first=stop_first):
                    (trade,) = self.replay({0: 1}, flip=side < 0, stop_first=stop_first)
                    self.assertEqual(
                        trade,
                        Trade(
                            OPEN + MINUTE,
                            OPEN + MINUTE,
                            OPEN + 2 * MINUTE,
                            side,
                            10000 + 2 * side,
                            10000 + movement * side,
                            reason,
                            122,
                        ),
                    )
                    self.assertEqual(trade.net_cents, net)

    def test_gap_precedes_extremes_adverse_open_and_capped_target(self):
        for side in (1, -1):
            for gap, reason, movement in ((-25, "stop", -27), (25, "target", 10)):
                with self.subTest(side=side, gap=gap):
                    self.bars[2] = Bar(OPEN + 2 * MINUTE, 10000 + gap * side, 10030, 9970, 10000)
                    (trade,) = self.replay({0: side}, stop_first=gap > 0)
                    self.assertEqual((trade.reason, trade.exit_ts), (reason, OPEN + 2 * MINUTE))
                    self.assertEqual(trade.exit, 10000 + movement * side)

    def test_target_is_measured_from_executed_entry(self):
        self.bars[1] = replace(self.bars[1], high=10010)
        self.bars[2] = replace(self.bars[2], high=10012)
        (trade,) = self.replay({0: 1})
        self.assertEqual((trade.reason, trade.seconds), ("target", 120))

    def test_pending_signal_cannot_be_replaced_or_bypass_cooldown(self):
        settings = replace(self.settings, max_hold_seconds=60, cooldown_seconds=90)
        self.bars[1] = replace(self.bars[1], high=10020, low=9980)
        first, second = self.replay({0: 1, 1: -1, 3: 1, 4: -1}, settings, delay_bars=1)
        self.assertEqual(
            (first.side, first.signal_ts, first.entry_ts, first.exit_ts),
            (1, OPEN + MINUTE, OPEN + 2 * MINUTE, OPEN + 3 * MINUTE),
        )
        self.assertEqual(
            (second.side, second.signal_ts, second.entry_ts),
            (-1, OPEN + 5 * MINUTE, OPEN + 6 * MINUTE),
        )

    def test_stop_budget_limits_streak_trade_count_and_gap_loss(self):
        schedule = {i: 1 for i in range(40)}
        # Six stop ticks plus two exit ticks and USD 1.22 round trip.
        for limits, count in (
            ({"daily_loss_cents": 521}, 0),
            ({"daily_loss_cents": 522}, 1),
            ({"max_consecutive_losses": 2}, 2),
            ({"max_trades": 3}, 3),
        ):
            with self.subTest(limits=limits):
                settings = replace(self.settings, **limits)
                self.assertEqual(len(self.replay(schedule, settings)), count)
        self.bars[2] = replace(self.bars[2], open=9980, low=9980)
        (trade,) = self.replay(schedule, replace(self.settings, daily_loss_cents=522))
        self.assertLess(trade.net_cents, -522)

    def test_entry_cutoff_and_session_exit_at_open(self):
        self.bars[-1] = replace(self.bars[-1], high=10100, low=9900)
        settings = replace(self.settings, max_hold_seconds=300)
        (trade,) = self.replay({383: 1}, settings)
        self.assertEqual(trade.entry_ts, self.bars[384].ts)  # 15:54 ET
        self.assertEqual((trade.exit_ts, trade.reason), (self.bars[389].ts, "session_end"))
        self.assertEqual(self.replay({384: 1}), [])
        self.assertEqual(self.replay({383: 1}, delay_bars=1), [])

    def test_invalid_horizon_signal_delay_and_session(self):
        with self.assertRaisesRegex(ValueError, "max_hold_seconds"):
            simulate_day(self.bars, Settings(max_hold_seconds=90))
        with self.assertRaisesRegex(ValueError, "signal"):
            self.replay({0: 2})
        for delay in (-1, True, 1.5):
            with self.assertRaisesRegex(ValueError, "delay_bars"):
                simulate_day(self.bars, self.settings, delay_bars=delay)
        for bars in (self.bars[:-1], [self.bars[0], *self.bars[:-1]], self.bars[::-1]):
            with self.assertRaises(ValueError):
                simulate_day(bars, self.settings)
