"""Offline recording replay with synthetic prices, option books and frozen models."""

import gzip
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant import v1_fit, v1_panel, v1_watch
    from quant.sp_setup import clock, full_sessions

DAY = "2024-12-02"  # Monday after Thanksgiving and a short Friday
SHORT = "2024-11-29"
HEADER = "timestamp,open,high,low,close,volume\n"


def row(i, day=DAY, values="100,100.05,99.95,100,1000"):
    return f"{day} {clock(i)}:00,{values}\n"


def chains(dates):
    return "date,expiry,right,strike,open_interest,iv,gamma\n" + "".join(
        f"{d},{DAY},{right},{strike},100,0.2,0.02\n"
        for d in dates
        for right in "CP"
        for strike in range(95, 106)
    )


def expert(n):
    # One constant leaf. Predict the largest positive payoff for Quick long.
    leaf = dict(left=[-1], right=[-1], feature=[-2], cut=[-2], values=[[1, 0, 0, 0, 0, 0]])
    return dict(
        mean=[0] * n,
        scale=[1] * n,
        weights=[[0] * 6] * n,
        intercept=leaf["values"][0],
        trees=[leaf],
    )


@unittest.skipUnless(RESEARCH, "requires the research extra")
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dates = full_sessions("2024-09-01", DAY)[-21:]
        cls.prior = dates[-3:-1]
        cls.history = HEADER + "".join(row(i, d) for d in dates[:-1] for i in range(390))
        bars = np.tile([100, 100.05, 99.95, 100, 1000], (390, 1))
        panel = v1_panel.build(dict.fromkeys(dates, bars), [io.StringIO(chains(cls.prior))])
        cls.fit = dict(
            version=v1_fit.VERSION,
            year=2024,
            asof="2023-12-29",
            schema=panel.schema,
            chart_slope=1,
            combined_slope=0,
            chart=expert(panel.chart.shape[1]),
            options=expert(panel.chart.shape[1] + panel.gamma.shape[1]),
        )

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.model = self.root / "2024.json.gz"
        self.bars = self.root / "bars.csv"
        self.chains = self.root / "chains.csv"
        self.save_fit()

    def save_fit(self, **changes):
        self.model.write_bytes(gzip.compress(json.dumps(self.fit | changes).encode()))

    def record(self, n, *, omit=(), changes=None):
        self.bars.write_text(
            self.history
            + "".join((changes or {}).get(i, row(i)) for i in range(n) if i not in omit)
        )

    def replay(self, *args, **kwargs):
        return v1_watch.replay(self.bars, self.model, *args, **kwargs)

    def test_entries_and_exits_wait_for_closed_minutes(self):
        self.record(34)
        self.assertIsNone(self.replay()["latest"])
        for n, stage in (
            (35, "pending"),
            (36, "pending"),
            (37, "open"),
            (39, "open"),
            (40, "closed"),
        ):
            with self.subTest(n=n):
                self.record(n)
                replay = self.replay()
                (trade,) = replay["trades"]
                self.assertEqual(trade["status"], stage)
                self.assertEqual(len(replay["latest"]["forecasts"]), 6)
                self.assertEqual(replay["latest"]["best_action"], 0)
                self.assertEqual(replay["latest"]["taken"], n < 37)
                if n >= 37:
                    self.assertEqual(replay["latest"]["reason"], "prior_attempt_active")
                if stage == "pending":
                    self.assertNotIn("entry_open", trade)
                if stage == "open":
                    self.assertEqual(trade["entry_open"], 100)
                    self.assertEqual(trade["stop"], 99.87)
                if stage != "closed":
                    self.assertNotIn("net", trade)
                    self.assertEqual(replay["realized_net_usd"], 0)
        self.assertEqual(trade["exit_time"], "10:09")
        self.assertEqual(trade["net"], -4.23)
        self.assertEqual(replay["realized_net_usd"], trade["net"])

    def test_stops_and_cooldown(self):
        self.record(37, changes={36: row(36, values="100,100,99,99,1000")})
        self.assertEqual(self.replay()["latest"]["reason"], "cooldown")
        self.record(45, changes={37: row(37, values="98,98,98,98,1000")})
        stopped = self.replay()
        self.assertEqual(stopped["latest"]["reason"], "daily_loss_limit")
        self.assertLess(stopped["realized_net_usd"], -150)
        self.assertEqual(len(stopped["trades"]), 1)
        self.record(390)
        full = self.replay()
        self.assertEqual(full["decisions"], 171)
        self.assertEqual(full["latest"]["time"], "15:45")
        self.assertEqual(full["latest"]["reason"], "attempt_limit")
        self.assertEqual(len(full["trades"]), 8)

    def test_only_two_preceding_full_session_chains_enable_blend(self):
        self.record(35)
        self.chains.write_text(chains([*self.prior, SHORT, DAY]))
        result = self.replay(self.chains)
        self.assertEqual(result["chain_asof"], "2024-11-27")
        self.assertEqual(result["latest"]["reason"], "below_net_hurdle")
        self.assertEqual(result["trades"], [])
        self.chains.write_text(chains([self.prior[-1], SHORT, DAY]))
        result = self.replay(self.chains)
        self.assertEqual(result["options_context"], "missing_prior_books")
        self.assertEqual(result["latest"], self.replay()["latest"])
        self.chains.write_text("asof,expiry,right,strike,open_interest,iv,gamma,spot\n")
        with self.assertRaisesRegex(ValueError, "historical"):
            self.replay(self.chains)

    def test_chart_fallback_for_insufficient_coverage_or_missing_previous_close(self):
        self.record(35)
        self.chains.write_text(chains(self.prior).replace(",100,0.2,", ",0,0.2,"))
        result = self.replay(self.chains)
        self.assertEqual(result["options_context"], "insufficient_book_coverage")
        self.chains.write_text(chains(self.prior))
        prior = self.bars.read_text().replace(row(389, self.prior[-1]), "")
        extra = full_sessions("2024-09-01", DAY)[-22]
        self.bars.write_text(
            HEADER + "".join(row(i, extra) for i in range(390)) + prior[len(HEADER) :]
        )
        result = self.replay(self.chains)
        self.assertEqual(result["options_context"], "missing_previous_close")
        self.assertEqual(result["latest"], self.replay()["latest"])

    def test_prefix_stops_at_gap_and_history_resets(self):
        self.record(90, omit={37})
        gap = self.replay()
        self.assertEqual(gap["status"], "gap")
        self.assertEqual(gap["missing_start"], "10:07")
        self.assertEqual(gap["trades"][0]["status"], "open")
        self.assertEqual(gap["realized_net_usd"], 0)
        self.bars.write_text(self.history + row(0, SHORT))
        self.assertEqual(self.replay()["status"], "short_session_excluded")
        self.bars.write_text(self.history + row(0, "2024-12-09"))
        self.assertEqual(self.replay()["complete_prior_sessions"], 20)
        self.bars.write_text(self.history + row(0, "2024-12-10"))
        self.assertEqual(self.replay()["complete_prior_sessions"], 0)
        self.assertEqual(self.replay()["status"], "insufficient_history")

    def test_invalid_recordings_and_models(self):
        self.record(35)
        with self.assertRaisesRegex(ValueError, "unfinished"):
            self.replay(now=datetime(2024, 12, 2, 10, 4, 59, tzinfo=v1_watch.ET))
        for lines in (row(1) * 2, row(1) + row(0), row(390), row(0, values="101,100,99,100,1")):
            self.bars.write_text(self.history + lines)
            with self.assertRaises(ValueError):
                self.replay()
        self.record(35)
        for change in (dict(year=2025), dict(asof=DAY), dict(schema=[["wrong"], ["g"], ["i"]])):
            self.save_fit(**change)
            with self.assertRaises(ValueError):
                self.replay()

    def test_cli_prints_and_saves_same_json_and_protects_previous_run(self):
        self.record(35)
        output = self.root / "last"
        args = [str(self.bars), "--model", str(self.model), "--out", str(output)]
        with redirect_stdout(io.StringIO()) as stream, redirect_stderr(io.StringIO()):
            self.assertEqual(v1_watch.main(args), 0)
            self.assertEqual(v1_watch.main(args), 1)
        result = json.loads(stream.getvalue())
        self.assertEqual(result, json.loads((output / "summary.json").read_text()))
        self.assertFalse(result["orders_enabled"])
        self.assertEqual(result["as_of_et"], "2024-12-02T10:05:00-05:00")
