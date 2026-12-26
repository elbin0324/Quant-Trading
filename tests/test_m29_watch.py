"""Timestamp, freshness, trigger and absence semantics for the offline stop example."""

import json
import tempfile
import unittest
from pathlib import Path

from quant.m29.watch import StopObserver, replay

START = "2025-01-02T10:56:00-05:00"


def mark(t, receipt=None, **prices):
    prefix = "2025-01-02T15:56:"
    return dict(
        event_at=prefix + t + "Z",
        received_at=prefix + (receipt or t) + "Z",
        **prices,
    )


class Watch(unittest.TestCase):
    def test_long_quote_threshold_latches(self):
        w = StopObserver(side="long", stop=100.00, activated_at=START)
        self.assertFalse(w.observe(mark("00", bid=100.01, ask=100.02))["triggered"])
        touch = w.observe(mark("01", "01.500", bid=100.00, ask=100.02))
        self.assertEqual(touch["basis"], "bid")
        self.assertTrue(touch["triggered"])
        self.assertEqual(touch["age_seconds"], 0.5)
        self.assertTrue(touch["gap"])  # receipt gap 1.5 seconds, event gap 1 second
        self.assertNotIn("fill", touch)
        with self.assertRaisesRegex(ValueError, "already"):
            w.observe(mark("02", last=99))

    def test_short_quote_and_jump(self):
        w = StopObserver(side="short", stop=100, activated_at=START)
        self.assertFalse(w.observe(mark("00.500", bid=99, ask=99.90))["triggered"])
        touch = w.observe(mark("03", bid=99.95, ask=102.00))
        self.assertTrue(touch["gap"])
        self.assertTrue(touch["triggered"])
        self.assertEqual((touch["basis"], touch["observed"]), ("ask", 102.0))
        self.assertEqual(touch["event_gap_seconds"], 2.5)

    def test_invalid_events_fail_without_advancing(self):
        w = StopObserver(side="long", stop=100, activated_at=START)
        self.assertFalse(w.observe(mark("01", "02", last=101))["triggered"])
        for record in [
            mark("01", last=90),
            mark("00.999", last=90),
            mark("01.5", "01.6", last=90),
            mark("02", "01", last=90),
            mark("02", "03.001", last=90),
            mark("02", bid=101, ask=100),
            mark("02", bid=100),
            mark("02", last=0),
            mark("02", last=float("nan")),
            mark("02", last=90, bid=89, ask=91),
            {"last": 90},
            mark("02", last=True),
            dict(event_at="2025-01-02T10:55:59-05:00", received_at=START, last=90),
            dict(event_at="2025-01-02T10:56:02", received_at=START, last=90),
            dict(event_at="2025-01-02T20:59:00Z", received_at="2025-01-02T20:59:00Z", last=90),
        ]:
            with self.subTest(record=record), self.assertRaises(ValueError):
                w.observe(record)
        self.assertTrue(w.observe(mark("02", last=99))["triggered"])

    def test_session_validation(self):
        for date in ("2025-01-01", "2025-01-04", "2024-12-24"):
            with self.subTest(date=date), self.assertRaises(ValueError):
                StopObserver(side="short", stop=100, activated_at=date + "T10:56:00-05:00")

    def test_file_ends_without_inferred_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ticks.jsonl"
            kwargs = dict(path=path, side="long", stop=100, activated_at=START)
            path.write_text("")
            self.assertEqual(replay(**kwargs)["status"], "empty")
            first = json.dumps(mark("00", last=102)) + "\n"
            path.write_text(first)
            obs = replay(**kwargs)
            self.assertEqual((obs["events"], obs["status"]), (1, "no_touch_observed"))
            path.write_text(first + json.dumps(mark("03", last=99)) + "\nnot consulted\n")
            obs = replay(**kwargs)
            self.assertEqual(
                (obs["events"], obs["gaps"], obs["status"]), (2, 1, "trigger_observed")
            )
            path.write_text(first + json.dumps(mark("01", "03", last=99)) + "\n")
            with self.assertRaisesRegex(ValueError, "Line 2 rejected"):
                replay(**kwargs)
