"""Exercise paper mode with local test writers and a controllable clock."""

import signal
import subprocess
import sys
import unittest
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quant import paper
from quant.engine import Engine
from quant.model import Settings
from quant.quotes import HEADER, Quote, format_quote, read_quotes
from quant.sessions import Sessions

NOW = datetime(2026, 3, 4, 12, 30, tzinfo=UTC)
FIRST = (HEADER + "\n").encode()


def row(seconds=0, size=1):
    q = Quote(NOW + timedelta(seconds=seconds), 84000, 84001, size, 2)
    return (format_quote(q) + "\n").encode()


class Clock:
    def __init__(self):
        self.seconds = 0
        self.actions = deque()

    def monotonic(self):
        return self.seconds

    def now(self, tz):
        return NOW + timedelta(seconds=self.seconds)

    def sleep(self, seconds):
        if self.actions:
            self.actions.popleft()()
        else:
            self.seconds += 46


class Child:
    code = None
    stubborn = killed = waited = False

    def poll(self):
        return self.code

    def send_signal(self, signum):
        if not self.stubborn:
            self.code = 0

    def kill(self):
        self.killed = True
        self.code = -9

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("test recorder", timeout)
        self.waited = True
        return self.code


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.enterContext(patch.object(paper, "time", self.clock))
        self.enterContext(patch.object(paper, "datetime", self.clock))
        self.spawn = self.enterContext(patch.object(subprocess, "Popen", side_effect=self.launch))
        self.prepare()

    def prepare(self, initial=None):
        self.initial = initial
        self.clock.seconds = 0
        self.out = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.out / "quotes.csv"
        self.stop = self.out / "STOP"
        self.child = Child()
        self.seen = []
        self.engine = SimpleNamespace(on_quote=self.seen.append)
        self.snapshots = []
        self.snapshot = self.snapshots.append

    def launch(self, *args, **kwargs):
        if self.initial is not None:
            self.file.write_bytes(self.initial)
        return self.child

    def run_capture(self):
        paper.run_paper(self.engine, self.out, "202603", 4002, 19, self.snapshot)

    def append(self, data):
        with self.file.open("ab") as stream:
            stream.write(data)

    def test_wait_for_writer_header_and_completed_row(self):
        self.clock.actions.extend(
            [
                lambda: self.append(FIRST[:5]),
                lambda: self.append(FIRST[5:] + row()[:-1]),
                lambda: self.assertEqual(self.seen, []),
                lambda: self.append(b"\n" + row(size=3)),
                self.stop.touch,
            ]
        )
        self.run_capture()
        self.assertEqual(
            self.spawn.call_args.args[0],
            [
                sys.executable,
                "-m",
                "quant.ibkr",
                "--month",
                "202603",
                "--output",
                str(self.file),
                "--port",
                "4002",
                "--client-id",
                "19",
            ],
        )
        self.assertEqual([q.bid_size for q in self.seen], [1, 3])
        self.assertEqual(self.snapshots, ["stopped by STOP file"])
        self.assertTrue(self.child.waited)

    def test_bad_feeds_stop_immediately(self):
        for payload, reason, count in (
            (b"wrong\n" + row(), "header", 0),
            (FIRST + b"\xff\n", "Invalid", 0),
            (FIRST + b"missing fields\n" + row(), "Invalid", 0),
            (FIRST + b"X" * 513, "Oversized", 0),
            (FIRST + row()[:-1], "Incomplete", 0),
            (FIRST + row(-5.1), "Stale", 0),
            (FIRST + row(0.000001), "future", 0),
            (FIRST + row() + row(-1) + row(), "backwards", 1),
            (FIRST + row(), "Stale recording", 1),
            (FIRST, "first live quote", 0),
            (None, "first live quote", 0),
        ):
            with self.subTest(reason=reason, count=count):
                self.prepare(payload)
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.run_capture()
                self.assertEqual(len(self.seen), count)
                self.assertIn("stopped after error", self.snapshots[-1])
                self.assertTrue(self.child.waited)

    def test_backlog_does_not_extend_deadline(self):
        self.initial = FIRST + row(-4)
        self.clock.actions.append(lambda: setattr(self.clock, "seconds", 1.1))
        with self.assertRaisesRegex(RuntimeError, "Stale recording"):
            self.run_capture()
        self.assertEqual(self.clock.seconds, 1.1)

    def test_detect_truncation(self):
        self.initial = FIRST + row()
        self.clock.actions.append(lambda: self.file.write_bytes(b""))
        with self.assertRaisesRegex(RuntimeError, "truncated"):
            self.run_capture()
        self.assertTrue(self.child.waited)

    def test_stopped_child_is_a_fault_even_on_zero_exit(self):
        self.child.code = 0
        self.initial = FIRST + row()
        with self.assertRaisesRegex(RuntimeError, "unexpectedly"):
            self.run_capture()
        self.assertTrue(self.child.waited)
        self.assertEqual(self.seen, [])

    def test_interrupt_and_force_reap(self):
        self.child.stubborn = True
        self.initial = FIRST + row()
        self.engine.on_quote = Mock(side_effect=KeyboardInterrupt)
        self.run_capture()
        self.assertEqual(self.snapshots, ["stopped by Ctrl+C"])
        self.assertTrue(self.child.killed)
        self.assertTrue(self.child.waited)

    def test_shutdown_signal_during_launch_restores_handler_and_reaps(self):
        previous = signal.getsignal(signal.SIGTERM)

        def interrupted_launch(*args, **kwargs):
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            return self.child

        self.spawn.side_effect = interrupted_launch
        self.run_capture()
        self.assertTrue(self.child.waited)
        self.assertEqual(self.snapshots, ["stopped by SIGTERM"])
        self.assertIs(signal.getsignal(signal.SIGTERM), previous)

    def test_existing_capture_is_never_read(self):
        self.file.write_bytes(FIRST + row())
        with self.assertRaisesRegex(RuntimeError, "new quotes.csv"):
            self.run_capture()
        self.spawn.assert_not_called()
        self.assertEqual(self.seen, [])

    def test_snapshot_interval_and_clean_stop(self):
        self.initial = FIRST + row()

        def advance():
            self.clock.seconds += 3
            self.append(row(self.clock.seconds))

        self.clock.actions.extend([advance] * 11 + [self.stop.touch])
        self.run_capture()
        self.assertEqual(len(self.seen), 12)
        self.assertEqual(self.snapshots, ["running", "running", "stopped by STOP file"])
        self.assertTrue(self.child.waited)

    def test_paper_and_replay_agree_on_synthetic_breakout(self):
        self.initial = FIRST
        self.engine = Engine(Settings.fast(), Sessions())

        def write_pair():
            self.clock.seconds += 1
            stamp = self.clock.now(UTC)
            bid = 84000 + self.clock.seconds
            for size in (8, 9):
                quote = Quote(stamp, bid, bid + 1, size, 1)
                self.append((format_quote(quote) + "\n").encode())

        self.clock.actions.extend([write_pair] * 75 + [self.stop.touch])
        self.run_capture()
        replay = Engine(Settings.fast(), Sessions())
        for quote in read_quotes(self.file):
            replay.on_quote(quote)
        self.assertEqual(self.engine.counts["quotes"], 150)
        self.assertGreater(len(self.engine.trades), 0)
        self.assertEqual(self.engine.trades, replay.trades)
        self.assertEqual(self.engine.counts, replay.counts)
        self.assertEqual(self.engine.net, replay.net)

    def test_report_error_closes_recorder_before_final_attempt(self):
        self.clock.actions.append(lambda: setattr(self.clock, "seconds", 16))

        def snapshot(status):
            if not status.startswith("stopped"):
                raise OSError("disk full")
            self.assertTrue(self.child.waited)
            self.snapshots.append(status)

        self.snapshot = snapshot
        with self.assertRaisesRegex(RuntimeError, "disk full"):
            self.run_capture()
        self.assertIn("disk full", self.snapshots[0])


class SubprocessTests(unittest.TestCase):
    def test_real_child_signalled_and_reaped_without_broker(self):
        program = """
import signal, sys, time
from datetime import UTC, datetime
signal.signal(getattr(signal, "SIGBREAK", signal.SIGINT), lambda *_: sys.exit(0))
with open(sys.argv[1], 'x') as stream:
    print(sys.argv[2], file=stream)
    stamp = datetime.now(UTC).isoformat()
    print(stamp + ',21000.00,21000.25,2,3', file=stream, flush=True)
    time.sleep(10)
"""
        out = Path(self.enterContext(TemporaryDirectory()))
        spawn = subprocess.Popen
        children = []

        def start_fake(command, **kwargs):
            path = command[command.index("--output") + 1]
            child = spawn([sys.executable, "-c", program, path, HEADER], **kwargs)
            children.append(child)
            return child

        engine = SimpleNamespace(on_quote=lambda quote: (out / "STOP").touch())
        self.enterContext(patch.object(subprocess, "Popen", side_effect=start_fake))
        self.enterContext(patch.object(paper, "_STARTUP_SECONDS", 3))
        statuses = []
        paper.run_paper(engine, out, "202603", 7497, 71, statuses.append)
        self.assertEqual(statuses[-1], "stopped by STOP file")
        self.assertEqual(children[0].returncode, 0)
