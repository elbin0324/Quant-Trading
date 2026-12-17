import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.bars import Bar
from quant.model import Settings
from quant.participation import Participation, _execute, _interval, _sessions, study

OPEN = datetime(2024, 4, 1, 13, 30, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HEADER = "timestamp,open,high,low,close,volume"


def window(total=30, move=7):
    start = 100 if move > 0 else 110
    return [
        (Bar(OPEN + i * MINUTE, start, 110, 100, start + move), v)
        for i, v in enumerate((10, 10, total - 20))
    ]


class ParticipationSignal(unittest.TestCase):
    def test_warmup_exact_threshold_short_and_clock_isolation(self):
        signal = Participation()
        for _ in range(20):
            self.assertEqual(signal.update(10, window()), 0)
            self.assertEqual(signal.update(15, window(100)), 0)
        self.assertEqual(signal.update(10, window(45)), 1)
        self.assertEqual(signal.update(15, window(45)), 0)
        self.assertEqual(signal.update(10, window(45, -7)), -1)
        self.assertEqual(signal.update(10, window(44)), 0)
        self.assertEqual(signal.update(10, window(45, 6)), 0)
        self.assertEqual(signal.update(10, [(Bar(OPEN, 100, 100, 100, 100), 50)] * 3), 0)

    def test_prior_even_median_excludes_current_and_gaps_expire(self):
        for total, answer in ((67, 0), (68, 1)):
            signal = Participation()
            for v in [30] * 10 + [60] * 10:
                signal.update(10, window(v))
            self.assertEqual(signal.update(10, window(total)), answer)
        self.assertEqual(signal.update(10, window(200)[:2]), 0)
        for _ in range(19):
            self.assertEqual(signal.update(10, window(30)), 0)
        self.assertEqual(signal.update(10, window(45)), 0)
        self.assertEqual(signal.update(10, window(45)), 1)


def minute(index, price=800):
    return Bar(OPEN + index * MINUTE, price, 2000, 1, price), 10


class TimedTrades(unittest.TestCase):
    def test_missing_entry_late_exit_cooldown_and_unresolved_exit(self):
        bars = {i: minute(i) for i in (11, 15, 16, 19, 21, 24, 29)}
        signals = {10: 1, 15: 1, 20: -1, 25: 1}
        trades, missed = _execute(OPEN.date(), bars, signals, Settings())
        self.assertEqual(missed, 1)
        first, second = trades
        self.assertEqual((first.reason, first.seconds), ("delayed_exit", 240))
        self.assertEqual((second.entry, second.exit, second.net_cents), (798, 802, -322))
        self.assertEqual(second.signal_ts, OPEN + 20 * MINUTE)
        with self.assertRaisesRegex(ValueError, "unresolved position"):
            _execute(OPEN.date(), {11: bars[11]}, signals, Settings())

    def test_risk_rechecked_under_stress_and_single_loss_can_break_budget(self):
        signals = {i: 1 for i in range(10, 120, 5)}
        bars = {}
        for i in signals:
            bars[i + 1] = minute(i + 1)
            bars[i + 4] = minute(i + 4, 808)
        for cost, expected in ((2, 20), (3, 4)):
            trades, _ = _execute(OPEN.date(), bars, signals, Settings(bar_cost_ticks=cost))
            self.assertEqual(len(trades), expected)
        bars[14] = minute(14, 400)
        trades, _ = _execute(OPEN.date(), bars, signals, Settings())
        self.assertEqual(len(trades), 1)
        self.assertLess(trades[0].net_cents, -Settings().daily_loss_cents)


class Study(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "selected.csv"

    def write(self, rows):
        self.path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")

    def test_calendar_keeps_missing_weekday_and_excludes_early_close_and_mourning(self):
        for dates, expected in (
            (
                ["2024-11-27", "2024-11-28", "2024-11-29", "2024-12-03"],
                ["2024-11-27", "2024-12-02", "2024-12-03"],
            ),
            (
                ["2025-01-08", "2025-01-09", "2025-01-13"],
                ["2025-01-08", "2025-01-10", "2025-01-13"],
            ),
        ):
            self.write([f"{day} 09:30:00,100,100,100,100,1" for day in dates])
            sessions = list(_sessions(self.path))
            self.assertEqual([str(day) for day, bars in sessions], expected)
            self.assertEqual([len(bars) for day, bars in sessions], [1, 0, 1])

    def test_input_validation_and_minimum_history(self):
        first = "2024-04-01 09:30:00,100,100,100,100,10"
        for bad in (
            first,
            first.replace("2024", "2026"),
            first.replace("09:30", "16:00"),
            "2024-04-01 09:31:00,100,100,100,100,0",
        ):
            self.write([first, bad])
            with self.assertRaisesRegex(ValueError, "selected.csv:3"):
                study(self.path)
        self.write([first])
        with self.assertRaisesRegex(ValueError, "warmup"):
            study(self.path)

    def synthetic(self, active):
        # Six consecutive five-session weeks. Only the 09:40 slot has a history.
        rows = []
        for i in range(30):
            day = OPEN.date() + timedelta(days=i + 2 * (i // 5))
            vol = 15 if i in active else 10
            rows.extend(f"{day} 09:{minute}:00,100,110,100,107,{vol}" for minute in (37, 38, 39))
            rows.extend(
                [
                    f"{day} 09:40:00,50,50,50,50,1000",
                    f"{day} 09:41:00,100,300,1,150,1000",
                    f"{day} 09:44:00,106,250,1,150,1000",
                ]
            )
        self.write(rows)
        return study(self.path)

    def test_partial_dates_delayed_open_timed_exit_and_costs(self):
        result, trades = self.synthetic(range(20, 30))
        self.assertEqual((result["sessions"], len(trades)), (10, 10))
        self.assertEqual(result["test"], ["2024-04-29", "2024-05-10"])
        self.assertEqual(result["audit"]["partial_sessions"], 30)
        self.assertEqual(result["audit"]["missing_minutes"], 30 * (390 - 6))
        self.assertEqual(result["interval"], [878, 878])
        self.assertEqual(result["reference_gross"], 12000)
        self.assertEqual(result["annual"]["2024"]["net"], 8780)
        self.assertEqual(result["stress"]["Extra tick"]["net"], 7780)
        self.assertEqual(result["stress"]["Stay flat"]["net"], 0)
        self.assertEqual(result["verdict"], "Further paper testing")
        first = trades[0]
        self.assertEqual((first.entry, first.exit, first.net_cents), (402, 422, 878))
        self.assertEqual(first.signal_ts, datetime(2024, 4, 29, 13, 40, tzinfo=UTC))
        self.assertEqual(first.entry_ts - first.signal_ts, MINUTE)
        self.assertEqual(first.seconds, 180)

    def test_zero_days_rejection_and_ten_session_blocks(self):
        result, trades = self.synthetic({29})
        self.assertEqual((result["active_sessions"], len(trades)), (1, 1))
        self.assertEqual(result["interval"], [87.8, 87.8])
        self.assertEqual(list(result["daily"].values()), [0] * 9 + [878])
        result, trades = self.synthetic(set())
        self.assertFalse(trades)
        self.assertEqual(result["verdict"], "Reject")
        self.assertEqual(_interval([1000] + [0] * 10), [0, 181.82])
