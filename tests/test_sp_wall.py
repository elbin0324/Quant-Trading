"""Offline end-to-end tests with the collector's own CSV and audit writer."""

import csv
import io
import json
import unittest
from collections import defaultdict
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import patch

from quant import sp_wall as wall
from quant import spy_options_ibkr as options

NOW = datetime(2026, 11, 25, 16, tzinfo=UTC)
EARLIER = NOW - timedelta(minutes=5)
TODAY, FRIDAY = NOW.date(), date(2026, 11, 27)
GAMMA = "gamma_usd_1pct"


@unittest.skipUnless(find_spec("exchange_calendars"), "requires the research extra")
class WallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.ids = {}
        self.output = self.root / "out"

    def capture(self, rows, *, name="chain", stamp=NOW, spot=100):
        path = self.root / f"{name}.csv"
        readings = {}
        for expiry, side, strike, oi, gamma in rows:
            key = (expiry, Decimal(strike), side)
            contract = NS(conId=self.ids.setdefault(key, len(self.ids) + 1), right=side)
            reading = options._Reading(contract)
            model = NS(gamma=gamma, impliedVol=0.2, undPrice=spot) if gamma is not None else None
            reading.update(
                NS(
                    time=stamp,
                    marketDataType=1,
                    halted=0,
                    modelGreeks=model,
                    callOpenInterest=oi,
                    putOpenInterest=oi,
                )
            )
            readings[key] = reading
        expiries = tuple({key[0] for key in readings})
        settings = options.Settings(path, expiries, Decimal(90), Decimal(110))
        feed = NS(ticker=NS(last=spot, lastTimestamp=stamp), errors=defaultdict(set))
        with redirect_stderr(io.StringIO()):
            options._publish(settings, readings, feed, stamp - timedelta(seconds=10), stamp)
        return path

    def change_audit(self, path, change):
        audit = path.with_suffix(".audit.json")
        value = json.loads(audit.read_text())
        change(value)
        audit.write_text(json.dumps(value))

    def run_cli(self, path, *extra):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            code = wall.main(
                [str(path), "--out", str(self.output), "--as-of", NOW.isoformat(), *extra]
            )
        return code, stream.getvalue()

    def test_cli_concentrations_across_expiries(self):
        path = self.capture(
            [
                (TODAY, "C", 100, 20, 0.03),
                (TODAY, "P", 100, 10, 0.01),
                (TODAY, "C", 101, 40, 0.01),
                (TODAY, "P", 101, 20, 0.03),
                (FRIDAY, "C", 100, 10, 0.05),
                (FRIDAY, "P", 100, 30, 0.01),
            ]
        )
        code, text = self.run_cli(path)
        self.assertEqual(code, 0, text)
        self.assertIn("replay", text)
        self.assertIn("$15,000.00", text)
        report = json.loads((self.output / "wall.json").read_text())
        self.assertEqual(report["current"]["status"], "all_selected_fields_received")
        self.assertEqual(report["calls"][GAMMA]["wall_strikes"], [100])
        self.assertAlmostEqual(report["calls"][GAMMA]["peak_share"], 11000 / 15000)
        self.assertEqual(report["calls"]["open_interest"]["wall_strikes"], [101])
        self.assertEqual(report["puts"][GAMMA]["wall_strikes"], [101])
        self.assertEqual(report["puts"]["open_interest"]["wall_strikes"], [100])
        self.assertNotIn("comparison", report["calls"][GAMMA])
        with (self.output / "strikes.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[2]["observed"], "2")
        self.assertEqual(float(rows[2]["amount"]), 11000)
        self.assertEqual(rows[2]["matched"], "")
        self.assertEqual(float(rows[3]["distance_pct"]), 1)
        self.assertEqual(self.run_cli(path)[0], 1)  # existing output protected

    def test_matched_changes_exclude_roll_and_hold_oi_fixed(self):
        prior = self.capture(
            [
                (TODAY, "C", 100, 10, 0.04),
                (TODAY, "C", 101, 20, 0.01),
                (TODAY, "C", 103, 2000, 0.01),
                (TODAY, "P", 100, 10, 0.01),
            ],
            name="prior",
            stamp=EARLIER,
        )
        path = self.capture(
            [
                (TODAY, "C", 100, 50, 0.02),
                (TODAY, "C", 101, 20, 0.03),
                (FRIDAY, "C", 103, 2000, 0.1),
                (TODAY, "P", 100, 10, None),
            ],
            spot=101,
        )
        code, text = self.run_cli(path, "--previous", str(prior))
        self.assertEqual(code, 0, text)
        self.assertIn("100 -> 101 -> 100", text)
        report = json.loads((self.output / "wall.json").read_text())
        self.assertEqual(report["calls"][GAMMA]["wall_strikes"], [103])
        change = report["calls"][GAMMA]["comparison"]
        self.assertEqual(change["matched"], 2)
        self.assertEqual(change["current_only"], 1)
        self.assertEqual(change["previous_only"], 1)
        self.assertEqual(change["oi_changed"], 1)
        self.assertEqual(change["shift_usd"], 0)
        self.assertEqual(change["revaluation_usd"], 0.8 * 101**2 - 6000)
        self.assertEqual(change["oi_update_usd"], 0.8 * 101**2)
        self.assertEqual(report["calls"]["open_interest"]["comparison"]["shift_usd"], -1)
        self.assertEqual(report["puts"]["open_interest"]["comparison"]["matched"], 1)
        self.assertEqual(report["puts"][GAMMA]["comparison"]["matched"], 0)
        self.assertIsNone(report["puts"][GAMMA]["comparison"]["shift_usd"])

    def test_fixed_oi_moving_gamma(self):
        prior = self.capture(
            [(TODAY, "C", 100, 20, 0.03), (TODAY, "C", 101, 15, 0.02)], name="prior", stamp=EARLIER
        )
        path = self.capture([(TODAY, "C", 100, 20, 0.01), (TODAY, "C", 101, 15, 0.03)])
        result, rows = wall.report(path, prior, NOW.isoformat())
        self.assertEqual(result["calls"][GAMMA]["comparison"]["shift_usd"], 1)
        self.assertEqual(result["calls"][GAMMA]["comparison"]["oi_update_usd"], 0)
        self.assertEqual(result["calls"]["open_interest"]["comparison"]["shift_usd"], 0)
        self.assertEqual(rows[2]["repriced_matched"], rows[2]["current_matched"])

    def test_missing_zero_tie_and_model_spot(self):
        path = self.capture(
            [
                (TODAY, "C", 100, 20, 0.03),
                (TODAY, "P", 100, 0, 0),
                (TODAY, "C", 101, 20, 0.02),
                (TODAY, "P", 101, None, 0.1),
                (TODAY, "C", 102, 1, None),
            ]
        )
        self.change_audit(path, lambda a: a["contracts"][0].update(model_underlying_price="98"))
        result, rows = wall.report(path, as_of=NOW.isoformat())
        self.assertEqual(result["current"]["status"], "partial")
        self.assertEqual(result["current"]["gamma_excluded_model_spot"], 1)
        self.assertEqual(result["current"]["missing_counterparts"], 1)
        self.assertEqual(result["calls"]["open_interest"]["wall_strikes"], [100, 101])
        self.assertEqual(result["calls"][GAMMA]["wall_strikes"], [101])
        self.assertEqual(result["puts"][GAMMA]["total"], 0)
        self.assertEqual(result["puts"][GAMMA]["wall_strikes"], [])
        self.assertIsNone(result["puts"][GAMMA]["peak_share"])
        self.assertEqual(rows[-2]["amount"], 0)
        self.assertIsNone(rows[-1]["amount"])

    def test_receipts_status_and_identity(self):
        stale = (NOW - timedelta(seconds=61)).isoformat()
        for i, update in enumerate(
            [
                lambda a: a.update(multiplier=10),
                lambda a: a.update(underlying="SPX"),
                lambda a: a.update(selected_contracts=3),
                lambda a: a.update(spot_last_trade=stale),
                lambda a: a.update(started=stale) or a["contracts"][0].update(model_received=stale),
                lambda a: a["contracts"][0].update(open_interest_received=stale),
                lambda a: a["contracts"][0].update(market_data_type=3),
                lambda a: a["contracts"][0].update(flags=["halted"]),
                lambda a: a["contracts"][0].update(ibkr_errors=[354]),
            ]
        ):
            path = self.capture([(TODAY, "C", 100, 5, 0.02)], name=str(i))
            self.change_audit(path, update)
            with self.subTest(case=i), self.assertRaises(ValueError):
                wall.report(path, as_of=NOW.isoformat())

    def test_bad_csv_and_coverage(self):
        path = self.capture([(TODAY, "C", 100, 5, 0.02)])
        header, row = path.read_text().splitlines()
        for bad in (
            "",
            row + "\n" + row,
            row.replace(",5,", ",5.1,"),
            row[:-1],
            row.replace("0.02", "-1"),
            row.replace("0.02", "NaN"),
        ):
            path.write_text(f"{header}\n{bad}\n")
            with self.subTest(row=bad):
                self.assertEqual(self.run_cli(path)[0], 1)
                self.assertFalse(self.output.exists())
        empty = self.capture([(TODAY, "C", 100, None, 0.01)], name="empty")
        with self.assertRaisesRegex(ValueError, "No reported open interest"):
            wall.report(empty, as_of=NOW.isoformat())

    def test_clock_session_and_comparison(self):
        path = self.capture([(TODAY, "C", 100, 5, 0.02)])
        for clock in (
            NOW - timedelta(seconds=1),
            NOW + timedelta(seconds=61),
            NOW.replace(tzinfo=None),
        ):
            with self.subTest(clock=clock), self.assertRaises(ValueError):
                wall.report(path, as_of=clock.isoformat())
        with self.assertRaisesRegex(ValueError, "earlier"):
            wall.report(path, path, NOW.isoformat())
        prior = self.capture([(TODAY, "C", 100, 5, 0.02)], name="prior", stamp=EARLIER)
        self.change_audit(prior, lambda a: a["contracts"][0].update(conId=9))
        with self.assertRaisesRegex(ValueError, "IBKR ID"):
            wall.report(path, prior, NOW.isoformat())
        close = NOW.replace(day=27, hour=18)  # Friday after Thanksgiving, early close
        closed = self.capture([(FRIDAY, "C", 100, 5, 0.02)], name="closed", stamp=close)
        with self.assertRaisesRegex(ValueError, "session"):
            wall.report(closed, as_of=close.isoformat())

    def test_default_clock_and_missing_audit(self):
        path = self.capture([(TODAY, "C", 100, 5, 0.02)])
        with patch.object(wall, "datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW + timedelta(seconds=60)
            self.assertEqual(wall.report(path)[0]["mode"], "snapshot")
            clock.now.return_value += timedelta(microseconds=1)
            with self.assertRaisesRegex(ValueError, "stale"):
                wall.report(path)
        alone = self.root / "alone.csv"
        alone.write_bytes(path.read_bytes())
        code, text = self.run_cli(alone)
        self.assertEqual(code, 1)
        self.assertIn("alone.audit.json", text)
        self.assertFalse(self.output.exists())
