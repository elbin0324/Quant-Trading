"""Synthetic SPY decisions and timestamped prints. No research archive required."""

import csv
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from decimal import Decimal
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    from quant.sp_study import spy_cash
    from quant.v1_snapshot import main, replay

HEADER = "timestamp,spy_price\n"
DAY = "2024-07-01"
ENTRY = Decimal("500.0123")


def trade(**kwargs):
    return (
        dict(
            date=DAY,
            policy="Quick",
            side=1,
            entry_at=36,
            horizon=3,
            stop_cents=5,
            target_cents=10,
            net=2.50,
        )
        | kwargs
    )


def path(moves, *, side=1, day=DAY):
    origin = datetime.fromisoformat(day + " 10:06:00")
    return "".join(
        f"{origin + timedelta(seconds=s)},{ENTRY + side * Decimal(str(move))}\n"
        for s, move in moves
    )


@unittest.skipUnless(RESEARCH, "requires the research extra")
class SnapshotReplay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "spy.csv"

    def run_case(self, prints, *trades):
        self.source.write_text(HEADER + prints)
        summary, rows = replay(list(trades), self.source)
        json.dumps((summary, rows), allow_nan=False)
        return summary, rows

    def test_first_observed_crossing_in_both_directions_with_subcents_and_costs(self):
        for side in (1, -1):
            for move, expected, reason in [
                (0.11, 0.10, "target"),
                (0.50, 0.10, "target"),
                (-0.05, -0.05, "stop"),
                (-0.34, -0.34, "stop"),
            ]:
                with self.subTest(side=side, move=move):
                    moves = [
                        (-1, 1),
                        (6, 0),
                        (9, 0.10),
                        (12, 0.1099),
                        (15, -0.0499),
                        (18, move),
                        (21, -4 * move),
                        (100, 1),
                    ]
                    summary, (row,) = self.run_case(path(moves, side=side), trade(side=side))
                    self.assertEqual(summary["exits"], {reason: 1})
                    self.assertEqual(row["entry_time"], "10:06:06")
                    self.assertEqual(row["entry_lag_seconds"], 6)
                    self.assertEqual(row["exit_time"], "10:06:18")
                    self.assertEqual(row["entry_price"], float(ENTRY))
                    self.assertAlmostEqual(row["exit_print"], float(ENTRY) + side * move)
                    self.assertAlmostEqual(row["exit_price"], float(ENTRY) + side * expected)
                    cash = spy_cash(float(ENTRY), row["exit_price"], side)
                    self.assertEqual(row["snapshot_net"], cash["net"])
                    self.assertEqual(row["snapshot_gross"], cash["gross"])
                    self.assertEqual(row["fees"], cash["fees"])
                    self.assertEqual(row["impact"], cash["impact"])

    def test_expiry_priority_fixed_to_original_schedule_and_first_print(self):
        for side in (1, -1):
            for move, expected, reason in [
                (0.02, 0.02, "time"),
                (-0.15, -0.15, "stop"),
                (0.11, 0.10, "target"),
                (0.105, 0.10, "time"),
            ]:
                with self.subTest(side=side, move=move):
                    moves = [(6, 0)] + [(i, 0.01) for i in range(9, 60, 3)]
                    moves += [(63, move), (66, -0.25)]
                    _, (row,) = self.run_case(path(moves, side=side), trade(side=side, horizon=1))
                    self.assertEqual(row["reason"], reason)
                    self.assertEqual(row["exit_time"], "10:07:03")
                    self.assertEqual(row["max_gap_seconds"], 6)
                    self.assertAlmostEqual(row["exit_price"], float(ENTRY) + side * expected)

    def test_disabled_barriers_and_overlapping_actions_do_not_affect_each_other(self):
        moves = [(0, 0), (3, 0.4), (6, -0.3)] + [(i, 0.2) for i in range(9, 61, 3)]
        timed = trade(stop_cents=None, target_cents=None, horizon=1, policy="Timed")
        _, rows = self.run_case(
            path(moves), timed, trade(target_cents=None), trade(stop_cents=None)
        )
        self.assertEqual([r["reason"] for r in rows], ["time", "stop", "target"])
        self.assertEqual([r["snapshot_gross"] for r in rows], [20, -30, 10])
        self.assertNotIn("status", timed)

    def test_missing_stale_and_discontinuous_paths_cannot_resume(self):
        for moves, status in [
            ([(-1, 0)], "missing_entry"),
            ([(7, 0), (10, 0.20)], "missing_entry"),
            ([(6, 0), (9, 0.02)], "missing_exit"),
            ([(0, 0), (7, -0.30), (10, 0.20)], "gap"),
            ([(i, 0) for i in range(-60, 1, 3)] + [(3, 0.2)], "stale_entry"),
            ([(i, 0) for i in range(-57, 4, 3)] + [(6, 0.2)], "stale_hold"),
            ([(i, 0) for i in range(0, 61, 3)] + [(63, 0.2)], "stale_hold"),
        ]:
            with self.subTest(status=status):
                summary, (row,) = self.run_case(path(moves), trade())
                self.assertFalse(row["matched"])
                self.assertEqual(row["status"], status)
                self.assertIsNone(row["snapshot_net"])
                self.assertIsNone(row["exit_price"])
                self.assertIsNone(summary["snapshot_net"])
                self.assertIsNone(summary["minute_net"])
                self.assertEqual(summary["unmatched_minute_net"], 2.5)
                if status.startswith("stale"):
                    self.assertEqual(row["max_flat_seconds"], 60)
        prints = path([(-59, 0), (0, 0), (3, 0.20)])
        _, (row,) = self.run_case(prints, trade())
        self.assertEqual(row["max_flat_seconds"], 59)
        self.assertTrue(row["matched"])

    def test_years_missing_days_and_unmatched_cash_do_not_enter_the_paired_totals(self):
        outside = trade(date="2026-04-02", net=99)
        missing = trade(date="2023-03-27", net=30)
        end = trade(date="2025-03-12", net=-1)
        prints = path([(0, 0), (3, -0.10)]) + path([(0, 0)], day=end["date"])
        summary, rows = self.run_case(
            prints, outside, trade(), missing, trade(date="2020-07-01", net=2), end
        )
        self.assertEqual(
            [r["status"] for r in rows],
            ["outside_window", "matched", "missing_date", "outside_window", "missing_exit"],
        )
        self.assertEqual(summary["scheduled"], 5)
        self.assertEqual(summary["in_window"], 3)
        self.assertEqual(summary["coverage"], 0.2)
        self.assertEqual(summary["window_coverage"], 1 / 3)
        self.assertEqual(summary["statuses"]["outside_window"], 2)
        self.assertEqual(summary["minute_net"], 2.5)
        self.assertEqual(summary["unmatched_minute_net"], 130)
        self.assertEqual(summary["snapshot_net"], rows[1]["snapshot_net"])
        self.assertAlmostEqual(summary["difference"], rows[1]["snapshot_net"] - 2.5)
        self.assertEqual(summary["years"]["2024"]["matched"], 1)
        self.assertEqual(summary["years"]["2024"]["coverage"], 1)
        self.assertIsNone(summary["years"]["2026"]["window_coverage"])
        self.assertEqual(summary["years"]["2026"]["coverage"], 0)
        self.assertIsNone(summary["years"]["2021"]["coverage"])
        self.assertEqual(list(rows[0]), list(rows[1]))

    def test_empty_ledger_and_header_only_archive(self):
        summary, rows = self.run_case("")
        self.assertEqual(rows, [])
        self.assertEqual(summary["scheduled"], 0)
        self.assertIsNone(summary["coverage"])
        summary, (row,) = self.run_case("", trade())
        self.assertEqual(row["status"], "missing_date")
        self.assertEqual(summary["window_coverage"], 0)

    def test_invalid_order_and_malformed_inputs_fail_even_after_an_exit(self):
        valid = path([(0, 0), (3, 0.3)])
        for invalid in [
            valid,
            path([(3, 0.4)]),
            path([(7, 0)], day="2024-06-28"),
            f"{DAY} 09:20:00,123\n",
            f"{DAY} 10:06:07.5,500\n",
            f"{DAY} 10:06:08,0\n",
            f"{DAY} 10:06:08,nan\n",
            f"{DAY} 10:06:08,1,2\n",
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_case(valid + invalid, trade())
        for invalid in [
            dict(side=0),
            dict(side=True),
            dict(horizon=0),
            dict(horizon=3.1),
            dict(entry_at=-1),
            dict(entry_at=389),
            dict(stop_cents=0),
            dict(target_cents=1.5),
            dict(date="20240701"),
            dict(net=float("nan")),
            dict(policy=""),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_case(valid, trade(**invalid))

    def test_cli_and_input_preservation(self):
        ledger = self.source.with_name("trades.csv")
        schedule = (
            "date,policy,entry_at,horizon,stop_cents,target_cents,side,net,extra\n"
            f"{DAY},Quick,36,3,,10,-1,3,ignored\n"
        )
        ledger.write_text(schedule)
        data = HEADER + path([(0, 0), (3, -0.2)])
        self.source.write_text(data)
        out = ledger.parent / "review"
        args = [str(ledger), str(self.source), "--out"]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main([*args, str(out)])
            with self.assertRaises(SystemExit):
                main([*args, str(ledger.parent)])
        self.assertEqual(ledger.read_text(), schedule)
        self.assertEqual(self.source.read_text(), data)
        self.assertEqual(json.loads((out / "summary.json").read_text())["matched"], 1)
        with (out / "trades.csv").open() as stream:
            self.assertEqual(next(csv.DictReader(stream))["reason"], "target")
