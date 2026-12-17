import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from quant.sessions import Sessions, Window

instant = datetime.fromisoformat


class SessionTests(unittest.TestCase):
    def load(self, content):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "hours.csv"
            path.write_text(content, encoding="utf-8")
            return Sessions.from_csv(path)

    def test_weekend_and_daily_boundaries(self):
        schedule = Sessions()
        for timestamp in (
            "2026-01-09T16:00:00-06:00",  # Friday close
            "2026-01-09T17:00:00-06:00",
            "2026-01-10T12:00:00-06:00",
            "2026-01-11T16:59:59.999999-06:00",
            "2026-01-12T15:15:00-06:00",
            "2026-01-12T15:29:59.999999-06:00",
            "2026-01-12T16:00:00-06:00",
            "2026-01-12T16:59:59.999999-06:00",
        ):
            with self.subTest(timestamp=timestamp):
                self.assertIsNone(schedule.window(instant(timestamp)))
        for timestamp, day in (
            ("2026-01-09T15:59:59.999999-06:00", 9),
            ("2026-01-11T17:00:00-06:00", 12),
            ("2026-01-12T00:00:00-06:00", 12),
            ("2026-01-12T15:14:59.999999-06:00", 12),
            ("2026-01-12T15:30:00-06:00", 12),
            ("2026-01-12T17:00:00-06:00", 13),
        ):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(schedule.window(instant(timestamp)).trade_date, date(2026, 1, day))

    def test_sunday_open_and_pause_follow_chicago_dst(self):
        schedule = Sessions()
        for start, end in (
            ("2026-03-01T23:00:00Z", "2026-03-02T21:15:00Z"),
            ("2026-03-08T22:00:00Z", "2026-03-09T20:15:00Z"),
            ("2026-10-25T22:00:00Z", "2026-10-26T20:15:00Z"),
            ("2026-11-01T23:00:00Z", "2026-11-02T21:15:00Z"),
        ):
            with self.subTest(start=start):
                opening, pause = instant(start), instant(end)
                self.assertIsNone(schedule.window(opening - timedelta(microseconds=1)))
                window = schedule.window(opening)
                self.assertEqual(window, Window(opening, pause, pause.date()))
                self.assertIs(window.start.tzinfo, UTC)
                self.assertIs(window.end.tzinfo, UTC)
                self.assertIsNone(schedule.window(pause))

    def test_csv_restricts_hours_and_keeps_trade_date_across_gaps(self):
        schedule = self.load(
            "start,end\n"
            "2026-01-11T18:00:00-06:00,2026-01-12T13:00:00Z\n"
            "2026-01-12T14:30:00Z,2026-01-12T12:00:00-06:00\n"
        )
        day = date(2026, 1, 12)
        first = Window(instant("2026-01-12T00:00:00Z"), instant("2026-01-12T13:00:00Z"), day)
        second = Window(instant("2026-01-12T14:30:00Z"), instant("2026-01-12T18:00:00Z"), day)
        self.assertIsNone(schedule.window(first.start - timedelta(seconds=1)))
        self.assertEqual(schedule.window(first.start), first)
        self.assertIsNone(schedule.window(first.end))
        self.assertEqual(schedule.window(second.start), second)
        self.assertIsNone(schedule.window(second.end))
        self.assertIsNone(schedule.window(second.end + timedelta(days=1)))
        self.assertEqual(schedule.window(first.start), first)

    def test_broad_csv_cannot_reopen_weekend_pause_or_maintenance(self):
        schedule = self.load("start,end\n2026-01-10T00:00:00Z,2026-01-13T00:00:00Z\n")
        self.assertIsNone(schedule.window(instant("2026-01-10T12:00:00Z")))
        day = date(2026, 1, 12)
        first = Window(instant("2026-01-11T23:00:00Z"), instant("2026-01-12T21:15:00Z"), day)
        last = Window(instant("2026-01-12T21:30:00Z"), instant("2026-01-12T22:00:00Z"), day)
        self.assertEqual(schedule.window(first.start), first)
        self.assertIsNone(schedule.window(first.end))
        self.assertEqual(schedule.window(last.start), last)
        self.assertIsNone(schedule.window(last.end))

    def test_rejects_naive_lookup(self):
        with self.assertRaises(ValueError):
            Sessions().window(datetime(2026, 1, 12, 12))

    def test_invalid_csv_fails_closed(self):
        header = "start,end\n"
        start, end = "2026-01-12T12:00:00Z", "2026-01-12T14:30:00Z"
        valid = f"{header}{start},{end}\n"
        for content in (
            "",
            header,
            "end,start\n",
            header + start,
            valid + "\n",
            valid + f"{start},{end}",
            valid + f"{start},{end},extra",
            f"{header}{end},{start}",
            f"{header}{end},{end}",
            f"{header}{start[:-1]},{end}",
            f"{header}{start},not-a-date",
            f"{header}{start[:-1]}+01:60,{end}",
            f"{header}{start[:-1]}.1234567Z,{end}",
            f'{header}"{start},{end}',
            valid + "2026-01-12T08:29:00-06:00,2026-01-12T09:00:00-06:00",
            valid + "2026-01-11T23:00:00Z,2026-01-12T00:00:00Z",
        ):
            with self.subTest(content=content), self.assertRaises(ValueError):
                self.load(content)
