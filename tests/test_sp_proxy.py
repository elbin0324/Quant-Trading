import json
import unittest
from datetime import datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    from quant.sp_proxy import compare


def trade(day="2024-03-08", side=1, net=5):
    return dict(date=day, side=side, enter_minute=1, exit_minute=4, gross=net + 5, net=net)


@unittest.skipUnless(RESEARCH, "Requires research extras")
class SnapshotComparison(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.spy = Path(temp.name) / "spy.csv"
        self.es = Path(temp.name) / "es.csv"

    def run_case(self, trades, spy, es):
        self.spy.write_text("timestamp,spy_price\n" + "".join(f"{s},{p}\n" for s, p in spy))
        self.es.write_text("timestamp,es_ticks\n" + "".join(f"{s},{p}\n" for s, p in es))
        result = compare(trades, self.spy, self.es)
        json.dumps(result, allow_nan=False)
        return result

    def test_first_print_signed_cash_and_costs_per_side(self):
        result = self.run_case(
            [trade(), trade(side=-1)],
            [
                ("2024-03-08 09:30:59", 398),
                ("2024-03-08 09:31:00", 400.0011),
                ("2024-03-08 09:31:03", 402),
                ("2024-03-08 09:34:06", 401.0022),
            ],
            [("2024-03-08 09:31:06", 20000), ("2024-03-08 09:34:00", 20004)],
        )
        long, short = result["ledger"]
        self.assertEqual(long["spy_entry_price"], 400.0011)
        self.assertEqual(long["spy_exit_lag_seconds"], 6)
        self.assertEqual(long["es_entry_timestamp_et"], "2024-03-08T09:31:06")
        self.assertEqual(long["es_exit_lag_seconds"], 0)
        for asset, gross, net, stress, short_net in (
            ("spy", 100.11, 95.26, 93.26, -104.95),
            ("es", 50, 20.52, -4.48, -79.48),
            ("mes", 5, 1.28, -1.22, -8.72),
        ):
            with self.subTest(asset=asset):
                self.assertEqual(long[asset + "_gross"], gross)
                self.assertEqual(long[asset + "_net"], net)
                self.assertEqual(long[asset + "_stress_net"], stress)
                self.assertEqual(short[asset + "_gross"], -gross)
                self.assertEqual(short[asset + "_net"], short_net)
        for row in result["rows"]:
            self.assertEqual(set(row), {"name", "n", "gross", "net", "unit", "description"})
            self.assertEqual(row["n"], 2)
        self.assertEqual(result["coverage"]["both"], 2)

    def test_staleness_uses_elapsed_time_only_through_first_print(self):
        start = datetime(2024, 3, 8, 9, 30)
        spy = [(start + timedelta(seconds=i), 400) for i in range(0, 61, 3)]
        # A fresh print at +3 s cannot replace a stale print at the boundary.
        spy.extend([("2024-03-08 09:31:03", 401), ("2024-03-08 09:34:01", 402)])
        es = [(start + timedelta(seconds=i), 20000) for i in range(1, 60, 3)]
        es.extend(
            [
                ("2024-03-08 09:31:00", 20000),
                ("2024-03-08 09:31:03", 20000),
                ("2024-03-08 09:34:00", 20001),
            ]
        )
        with patch("quant.sp_proxy._CHUNK", 5):
            result = self.run_case([trade()], spy, es)
        (record,) = result["ledger"]
        self.assertEqual(record["spy_entry_unchanged_seconds"], 60)
        self.assertEqual(record["spy_status"], "stale")
        self.assertIsNone(record["spy_net"])
        self.assertEqual(record["es_entry_unchanged_seconds"], 59)
        self.assertEqual(record["es_status"], "matched")
        self.assertEqual(result["coverage"]["spy_stale"], 1)
        self.assertEqual(result["coverage"]["both"], 0)

    def test_distinct_paired_baselines_and_incomplete_legs(self):
        # The first and second files each cover two trades, with one in common.
        result = self.run_case(
            [trade("2024-03-12", net=7), trade(net=10), trade("2024-03-11", net=-3)],
            [
                ("2024-03-08 09:31:01", 401),
                ("2024-03-08 09:34:01", 402),
                ("2024-03-11 09:30:59", 400),
                ("2024-03-11 09:34:03", 402),
                ("2024-03-12 09:31:02", 402),
                ("2024-03-12 09:34:03", 403),
            ],
            [
                ("2024-03-08 09:31:00", 20000),
                ("2024-03-08 09:34:07", 20100),
                ("2024-03-11 09:31:00", 20100),
                ("2024-03-11 09:34:01", 20120),
                ("2024-03-12 09:31:01", 20120),
                ("2024-03-12 09:34:02", 20140),
            ],
        )
        self.assertEqual(
            result["coverage"],
            dict(
                total=3,
                spy_matched=2,
                spy_missing=1,
                spy_stale=0,
                es_matched=2,
                es_missing=1,
                es_stale=0,
                both=1,
            ),
        )
        shared, only_spy, only_es = result["ledger"]
        self.assertEqual(shared["es_entry_unchanged_seconds"], 0)
        self.assertEqual(only_spy["es_exit_status"], "missing")
        self.assertIsNone(only_spy["mes_net"])
        self.assertIsNone(only_es["spy_entry_price"])
        self.assertEqual(list(only_spy), list(only_es))
        rows = {row["name"]: row for row in result["rows"]}
        self.assertEqual(rows["SPY opens on SPY matches"]["net"], 17)
        self.assertEqual(rows["SPY opens on ES matches"]["net"], 4)
        self.assertEqual(rows["SPY snapshots"]["n"], 2)
        self.assertEqual(rows["SPY on joint matches"]["net"], shared["spy_net"])
        self.assertEqual(rows["ES snapshots"]["n"], 2)

    def test_missing_takes_precedence_and_no_trades(self):
        es = [("2024-03-08 09:33:00", 20000), ("2024-03-08 09:34:00", 20000)]
        result = self.run_case([trade()], [], es)
        (row,) = result["ledger"]
        self.assertEqual((row["es_entry_status"], row["es_exit_status"]), ("missing", "stale"))
        self.assertEqual(result["coverage"]["es_missing"], 1)
        self.assertEqual(result["coverage"]["es_stale"], 0)
        self.assertTrue(all(r["n"] == 0 for r in result["rows"]))
        self.assertEqual(compare([], self.spy, self.es)["ledger"], [])

    def test_invalid_inputs(self):
        stamp = "2024-03-08 09:31:01"
        with patch("quant.sp_proxy._CHUNK", 1):
            for next_stamp in (stamp, "2024-03-08 09:31:00"):
                with self.assertRaisesRegex(ValueError, "strictly increasing"):
                    self.run_case([trade()], [(stamp, 405), (next_stamp, 406)], [])
        for bad in (0, "NaN", "inf", -1):
            with self.assertRaises(ValueError):
                self.run_case([trade()], [(stamp, bad)], [])
        with self.assertRaises(ValueError):
            self.run_case([trade()], [], [(stamp, 1234.5)])
        for t in (trade(side=0), trade() | {"enter_minute": -1}, trade() | {"exit_minute": 390}):
            with self.assertRaises(ValueError):
                self.run_case([t], [], [])
