"""Entirely invented paper-capture clocks, including restarts and absent dates."""

import json
import unittest
from datetime import UTC, datetime, timedelta
from functools import partial
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    from quant.m19 import Frame
    from quant.m19_stream import load as original
    from quant.m20 import Packet
    from quant.m20_calendar import load
    from tests.test_m19_stream import DAY, START, stream
    from tests.test_m19_stream import packet as raw_packet
    from tools.m19_replay import fixture

    packet = partial(raw_packet, price=6000)


def pair(start, **kwargs):
    return [
        packet(start, **kwargs),
        packet(start, "MES", **kwargs),
        packet(start + 1, **kwargs),
    ]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class RegisteredCalendar(unittest.TestCase):
    def test_calendar_preserves_unobserved_dates_and_skips_holiday(self):
        frames, packets, report = load([fixture()], "2026-01-14", "2026-01-19")
        self.assertEqual(list(frames), ["2026-01-14", DAY, "2026-01-16"])
        self.assertEqual(frames.keys(), packets.keys())
        self.assertEqual(report["scheduled"], list(frames))
        self.assertEqual(report["eligible"], list(frames))
        self.assertEqual(report["closed"], ["2026-01-17", "2026-01-18", "2026-01-19"])
        self.assertEqual(report["partial"], [DAY])
        self.assertEqual(report["missing"], ["2026-01-14", "2026-01-16"])
        self.assertFalse(report["coverage_complete"] or report["calendar_verified"])
        self.assertFalse(report["feed_verified"])
        for day in report["missing"]:
            self.assertEqual((frames[day], packets[day]), ([], []))
            self.assertIsNone(report["days"][day]["first_s"])
            self.assertEqual(report["days"][day]["absent_es"], 82799)
        self.assertEqual(frames[DAY], original(fixture())[DAY])
        self.assertEqual(len(packets[DAY]), 4400)
        self.assertEqual(report["days"][DAY]["decision_window"]["paired"], 2200)
        self.assertEqual(report["sources"][0]["discarded_tail_packets"], 2)
        json.dumps(report, allow_nan=False)

    def test_roll_sessions_are_scheduled_but_no_eligible_days(self):
        day = "2026-03-12"
        frames, _, report = load([fixture(day)], day, "2026-03-18")
        self.assertEqual(len(report["roll"]), 5)
        self.assertEqual(list(frames), report["roll"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["eligible"], [])
        self.assertFalse(report["coverage_complete"])
        self.assertEqual(report["days"][day]["decision_window"]["expected_seconds"], 0)

    def test_required_window_and_invalid_or_empty_sources(self):
        for start, end in [
            ("20260115", DAY),
            (DAY, "2026-01-14"),
            (DAY, "2026-01-32"),
            ("2026-01-17", "2026-01-18"),
            ("2026-01-16", "2026-01-16"),
            (None, DAY),
        ]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                load([stream(*pair(0))], start, end)
        for sources in [
            [],
            [stream()],
            [stream(packet(0), packet(0.1, "MES"))],
            [stream(*pair(0)), stream(packet(88))],
            [stream(packet(0), packet(1, price=6000.1))],
            [stream(packet(1), packet(0.5))],
        ]:
            with self.assertRaises(ValueError):
                load(sources, DAY, DAY)

    def test_recorder_limits_are_in_points(self):
        rows = [packet(0, price=1000), packet(0, "MES", price=99999.75), packet(1, price=100000)]
        frames, _, _ = load([stream(*rows)], DAY, DAY)
        self.assertEqual(frames[DAY], [Frame(57601, 4000, 1, 399999, 400000, 1, 3)])
        for bad in [
            packet(1, price=999.75),
            packet(1, price=100000.25),
            packet(1, "MES", price=0.25),
            packet(1, "MES", price=100000),
        ]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "price bounds"):
                load([stream(*rows, bad)], DAY, DAY)
        with self.assertRaisesRegex(ValueError, "expiry range"):
            load([stream(*pair(0, expiry="21000319"))], DAY, DAY)

    def test_watchdog_gaps_count_each_stream_and_outage_once(self):
        rows = [packet(0), packet(0, "MES"), packet(29), packet(30), packet(31), packet(62)]
        _, _, report = load([stream(*rows)], DAY, DAY)
        self.assertEqual(report["sources"][0]["watchdog_gaps"], 2)

    def test_eastern_evening_and_unfinished_next_day(self):
        # Summer 21:00 UTC starts maintenance, 22:00 starts the following session.
        start = datetime(2026, 7, 1, 20, 59, 58, tzinfo=UTC)
        rows = [packet(i, start=start, expiry="20260918") for i in (0, 1, 2, 3602, 3603)]
        frames, packets, report = load([stream(*rows[:-1])], "2026-07-01", "2026-07-02")
        self.assertEqual(frames["2026-07-01"], [Frame(82799, 24000, 1)])
        self.assertEqual(packets["2026-07-02"], [])
        self.assertEqual(report["missing"], ["2026-07-02"])
        frames, packets, _ = load([stream(*rows)], "2026-07-01", "2026-07-02")
        self.assertEqual(frames, original(stream(*rows)))
        self.assertEqual(packets["2026-07-02"][0].s, 1)

    def test_legacy_pause_distinguishes_supplied_from_scheduled(self):
        for d, expected, paired in [(24, 81899, 1), (28, 82799, 2)]:
            day = f"2021-06-{d}"
            start = datetime(2021, 6, d, 20, 14, 58, tzinfo=UTC)
            rows = [packet(i, k, start=start) for i in range(3) for k in ("ES", "MES")]
            _, _, report = load([stream(*rows)], day, day)
            info = report["days"][day]
            self.assertEqual(info["paired"], 2)
            self.assertEqual(info["scheduled_paired"], paired)
            self.assertEqual(info["expected_seconds"], expected)
            self.assertEqual(info["missing_es"], expected - paired)

    def test_ties_ages_absence_and_prefix_parity(self):
        rows = [
            packet(0.125, stamp=-2),
            packet(0.25, "MES", stamp=-2),
            packet(0.5, stamp=-1, size=3),
            packet(0.5, price=6001, size=7),
            packet(2.75, "MES", stamp=3, price=6001),
            packet(3, "MES"),
            packet(4, size=9),
        ]
        frames, packets, report = load([stream(*rows)], DAY, DAY)
        self.assertEqual(frames, original(stream(*rows)))
        self.assertEqual(frames[DAY][0], Frame(57601, 24004, 10))
        self.assertEqual(packets[DAY][0], Packet(57601, 125000, 3, "ES", 24000, 1))
        self.assertEqual(packets[DAY][4], Packet(57603, 750000, 0, "MES", 24004, 1, 24005, 3))
        prefix, earlier, _ = load([stream(*rows[:5])], DAY, DAY)
        self.assertEqual(prefix[DAY], frames[DAY][:2])
        self.assertEqual(earlier[DAY], packets[DAY][:4])
        info = report["days"][DAY]
        self.assertEqual((info["stale_only_es"], info["stale_only_mes"]), (0, 1))
        self.assertEqual(info["absent_mes"], 82796)
        self.assertEqual(info["missing_mes"], info["absent_mes"] + info["stale_only_mes"])
        self.assertEqual(info["longest_paired_run"], 0)

    def test_restart_suppresses_each_tail_and_forces_explicit_gap(self):
        frames, packets, report = load([stream(*pair(13)), stream(*pair(0))], DAY, DAY)
        self.assertEqual([p.s for p in packets[DAY]], [57601, 57601, 57614, 57614])
        self.assertEqual(frames[DAY][1:-1], [Frame(i) for i in range(57602, 57614)])
        info = report["days"][DAY]
        self.assertEqual(info["restart_gaps"], [{"first_s": 57602, "last_s": 57613}])
        self.assertEqual([seg["source"] for seg in info["segments"]], [2, 1])
        self.assertEqual(info["status"], "partial")
        self.assertEqual(info["longest_paired_run"], 1)
        self.assertEqual(info["segments"][0]["contracts"], {"ES": 11, "MES": 12})

    def test_restart_rejects_overlap_short_gap_and_contract_switch(self):
        altered = [r.replace(",11,", ",15,") for r in pair(20)]
        roll = [
            r.replace(",11,", ",15,").replace(",12,", ",16,") for r in pair(20, expiry="20260619")
        ]
        for other in [pair(0), pair(1), pair(12), altered, roll, [packet(20), packet(21)]]:
            with self.subTest(other=other), self.assertRaises(ValueError):
                load([stream(*pair(0)), stream(*other)], DAY, DAY)
        tomorrow = [packet(i, start=START + timedelta(days=1)) for i in (0, 1)]
        for other in [
            [r.replace(",11,", ",15,") for r in tomorrow],
            [r.replace("20260320", "20260619") for r in tomorrow],
        ]:
            with self.assertRaises(ValueError):
                load([stream(*pair(0)), stream(*other)], DAY, "2026-01-16")


if __name__ == "__main__":
    unittest.main()
