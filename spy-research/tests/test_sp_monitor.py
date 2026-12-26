"""Synthetic SPY minutes only. No network, account or broker library required."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if find_spec("exchange_calendars"):
    from quant import sp_monitor as watch
    from quant.sp_setup import full_sessions, read_bars
    from quant.sp_study import evaluate_period

HEADER = "timestamp,open,high,low,close,volume\n"
DAY = "2026-11-30"  # Monday following a holiday and a short session.
SHORT = "2026-11-27"
STEPS = [
    "99.20,99.40,98.98,99.25,1000",
    "99.30,99.52,99.24,99.50,2000",
    "99.48,99.55,99.37,99.45,1000",
    "99.45,99.48,97.95,98.10,1000",  # During the delay the sweep fails. No cancellation.
    "98.10,98.60,98.00,98.55,1000",
    "98.55,98.65,98.00,98.63,1000",
    "98.63,99.00,98.55,98.89,1000",
    "98.89,99.00,98.70,98.98,1000",
]


def row(day, i, values="100,101,99,100,1000"):
    return f"{day} {watch.clock(i)}:00,{values}\n"


def when(t, day=DAY):
    return datetime.fromisoformat(f"{day}T{t}").replace(tzinfo=watch.ET)


@unittest.skipUnless(find_spec("exchange_calendars"), "requires the research extra")
class MonitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dates = full_sessions("2026-10-01", SHORT)[-20:]
        cls.history = HEADER + "".join(row(d, i) for d in dates for i in range(390))
        cls.history += "".join(row(SHORT, i, "100,150,50,100,4000") for i in range(210))

    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())) / "watch"
        self.path = self.out.parent / "bars.csv"
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.now = self.enterContext(patch.object(watch, "_now", return_value=when("09:38:15")))
        self.command = [str(self.path), "--out", str(self.out)]

    def snapshot(self):
        return json.loads((self.out / "snapshot.json").read_text())

    def append(self, data):
        with self.path.open("a", encoding="ascii") as stream:
            stream.write(data)

    def test_completed_bars_gate_each_stage_and_match_study(self):
        self.path.write_text(self.history)
        rec = watch.Recording(self.path)
        for i, values in enumerate(STEPS):
            self.append(row(DAY, i, values))
            self.assertTrue(rec.refresh(when("09:31:15") + i * watch.MINUTE, follow=True))
            session = rec.session
            self.assertEqual(session["complete_prior_sessions"], 20)
            long, short = session["setups"]
            self.assertEqual((long["level"], short["level"]), (99, 101))
            self.assertEqual(short["state"], "untouched")
            trades = session["trades"]
            if i < 2:
                self.assertEqual(long["state"], ("await_push", "await_retest")[i])
                self.assertEqual(trades, [])
                continue
            self.assertEqual(long["state"], "confirmed")
            self.assertEqual(long["volume_rank"], 1.0)
            self.assertTrue(long["selected"])
            (trade,) = trades
            self.assertEqual(trade["signal_known"], "09:33")
            self.assertEqual(trade["entry_time"], "09:34")
            self.assertEqual(trade["exit_time"], "09:37")
            self.assertEqual(
                trade["status"], "pending" if i < 4 else "holding" if i < 7 else "closed"
            )
            self.assertEqual("entry_open" in trade, i >= 4)
            if i < 7:
                self.assertNotIn("net", trade)
                self.assertEqual(session["realized_net_usd"], 0)
        days, _ = read_bars(self.path, end=DAY, live=True)
        (expected,) = evaluate_period(days, DAY, DAY)["ledgers"]["prior"]
        for key in ("entry", "exit", "gross", "fees", "impact", "net", "mae", "wick_warning"):
            self.assertEqual(trade[key], expected[key])
        self.assertEqual(session["realized_net_usd"], expected["net"])

    def test_gap_freezes_holding_without_an_invented_exit(self):
        self.path.write_text(
            self.history + "".join(row(DAY, i, v) for i, v in enumerate(STEPS) if i != 5)
        )
        self.assertEqual(watch.main(self.command), 0)
        snap = self.snapshot()
        self.assertEqual(snap["input"]["freshness"], "gap")
        self.assertEqual(snap["session"]["missing_start"], "09:35")
        self.assertEqual(snap["session"]["trades"][0]["status"], "holding")
        self.assertEqual(snap["session"]["realized_net_usd"], 0)

    def test_weak_volume_cannot_arm_even_on_successful_retest(self):
        lines = [row(DAY, i, v.replace("2000", "500")) for i, v in enumerate(STEPS)]
        self.path.write_text(self.history + "".join(lines))
        self.assertEqual(watch.main(self.command), 0)
        session = self.snapshot()["session"]
        self.assertEqual(session["setups"][0]["state"], "weak_volume")
        self.assertFalse(session["setups"][0]["selected"])
        self.assertEqual(session["trades"], [])

    def test_missing_history_offline_and_new_output_directory(self):
        self.path.write_text(HEADER + row(DAY, 0).rstrip())
        before = self.path.read_bytes()
        self.assertEqual(watch.main(self.command), 0)
        snap = self.snapshot()
        self.assertEqual(json.loads(self.output.getvalue()), snap)
        self.assertEqual(snap["session"]["status"], "insufficient_history")
        self.assertEqual(snap["mode"], "simulation_only")
        self.assertFalse(snap["orders_enabled"])
        self.assertEqual(watch.main(self.command), 1)
        self.assertEqual(self.snapshot(), snap)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([p.name for p in self.out.iterdir()], ["snapshot.json"])

    def test_follow_partial_line_clock_staleness_and_stop(self):
        partial = row(DAY, 1, STEPS[1])
        self.path.write_text(self.history + row(DAY, 0, STEPS[0]) + partial[:-4])
        self.now.return_value = when("09:32:10")

        def complete():
            snap = self.snapshot()
            self.assertTrue(snap["input"]["partial_line_ignored"])
            self.assertEqual(snap["session"]["setups"][0]["state"], "await_push")
            self.append(partial[-4:])

        def stall():
            snap = self.snapshot()
            self.assertEqual(snap["input"]["freshness"], "fresh")
            self.assertEqual(snap["session"]["setups"][0]["state"], "await_retest")
            self.now.return_value = when("09:33:31")

        def stop():
            self.assertEqual(self.snapshot()["input"]["freshness"], "stale")
            (self.out / "STOP").touch()

        steps = iter([complete, stall, stop])
        with patch.object(watch.time, "sleep", side_effect=lambda _: next(steps)()):
            self.assertEqual(watch.main(self.command + ["--follow"]), 0)
        self.assertEqual(self.snapshot()["monitor"], "stopped")

    def test_final_settled_bar_at_short_close_then_weekend(self):
        self.path.write_text(HEADER + "".join(row(SHORT, i) for i in range(209)))
        self.now.return_value = when("13:00:01", SHORT)

        def final(_):
            self.assertEqual(self.snapshot()["monitor"], "following")
            self.append(row(SHORT, 209))
            self.now.return_value = when("13:00:12", SHORT)

        with patch.object(watch.time, "sleep", side_effect=final) as pause:
            self.assertEqual(watch.main(self.command + ["--follow"]), 0)
        pause.assert_called_once()
        snap = self.snapshot()
        self.assertEqual(snap["monitor"], "closed")
        self.assertEqual(snap["scheduled_close_et"], "13:00")
        self.assertEqual(snap["session"]["status"], "short_session_excluded")
        self.assertEqual(snap["session"]["trades"], [])
        self.now.return_value = when("11:30:00", "2026-11-28")
        self.assertEqual(
            watch.main([str(self.path), "--out", str(self.out / "weekend"), "--follow"]), 0
        )
        weekend = json.loads((self.out / "weekend" / "snapshot.json").read_text())
        self.assertEqual(weekend["market"], "closed")
        self.assertEqual(weekend["input"]["freshness"], "closed")
        self.assertIsNone(weekend["scheduled_close_et"])

    def test_duplicate_future_invalid_and_mutated_bars_fail_closed(self):
        for i, data in enumerate(
            [
                row(DAY, 0) * 2,
                row(DAY, 9),
                row(DAY, 0, "101,100,99,99,1"),
                row("2026-11-28", 0),
                row(DAY, 1) + row(DAY, 0),
            ]
        ):
            with self.subTest(i=i):
                self.path.write_text(HEADER + data)
                out = self.out / str(i)
                self.assertEqual(watch.main([str(self.path), "--out", str(out)]), 1)
                self.assertEqual(
                    json.loads((out / "snapshot.json").read_text())["monitor"], "error"
                )
        self.path.write_text(HEADER + row(DAY, 0))
        rec = watch.Recording(self.path)
        rec.refresh(self.now.return_value, True)
        self.path.write_text(HEADER + row(DAY, 0, STEPS[0]))
        with self.assertRaisesRegex(ValueError, "changed"):
            rec.refresh(self.now.return_value, True)
        self.path.write_text(HEADER)
        with self.assertRaisesRegex(ValueError, "truncated"):
            rec.refresh(self.now.return_value, True)
