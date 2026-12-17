"""Small synthetic archives and tampering tests requiring only the standard library."""

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from quant import v1_verify as verify

DAY = "2020-01-02"


def trade(t):
    return dict(
        date=DAY,
        time=verify.clock(t),
        minute=str(t),
        policy="Quick",
        side="1",
        action="0",
        horizon="3",
        expected="1",
        has_book="False",
        risk="0.1",
        entry_at=str(t + 1),
        entry_time=verify.clock(t + 1),
        entry="100.01",
        exit_at=str(t + 4),
        exit_time=verify.clock(t + 4),
        exit="99.99",
        reason="time",
        gross="0",
        impact="2",
        fees="2.23",
        net="-4.23",
        both="False",
    )


class VerificationTest(unittest.TestCase):
    def test_manifest_allows_nested_diagnostics_but_rejects_escapes_and_bad_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "models").mkdir()
            hashes = {}
            for name in verify.CORE | {"models/2017.json.gz", "extra.csv"}:
                (root / name).write_bytes(b"sample")
                hashes[name] = hashlib.sha256(b"sample").hexdigest()
            manifest = root / "sha256.json"
            manifest.write_text(json.dumps(hashes))
            self.assertEqual(verify.manifest(root), hashes)
            for name in ("../outside", "/outside", "models/../extra.csv", "extra.csv"):
                manifest.write_text(json.dumps(hashes | {name: "bad"}))
                with self.assertRaises(ValueError):
                    verify.manifest(root)
            del hashes["trades.csv"]
            manifest.write_text(json.dumps(hashes))
            with self.assertRaisesRegex(ValueError, "coverage"):
                verify.manifest(root)

    def test_same_year_training_date_fails_even_if_model_matches_fold(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "models").mkdir()
            name = "models/2017.json.gz"
            fold = dict(year=2017, asof="2017-01-03")
            (root / name).write_bytes(gzip.compress(json.dumps(fold).encode()))
            with self.assertRaisesRegex(ValueError, "training cutoff"):
                verify.models(root, {name}, dict(end="2017-12-29", folds=[fold]), [])

    def test_ledger_enforces_fees_spacing_and_attempts(self):
        trades = [trade(35 + i * 6) for i in range(9)]
        verify.ledger(trades[:8], "Integrated")
        for invalid in (trades, [trade(35), trade(39)], [trade(35) | {"fees": "0"}]):
            with self.assertRaises(ValueError):
                verify.ledger(invalid, "Integrated")

    def test_drawdown_includes_initial_zero_and_idle_sessions(self):
        days = [DAY, "2020-01-03"]
        stats = dict(
            days=2,
            trades=1,
            unresolved=0,
            net=-4.23,
            gross=0,
            drawdown=4.23,
            worst_day=-4.23,
            active_days=1,
            active_months=1,
            with_options=0,
            ambiguous=0,
        )
        self.assertEqual(verify.summary(stats, days, [trade(35)], "all"), {DAY: -4.23, days[1]: 0})
        stats["drawdown"] = 0
        with self.assertRaisesRegex(ValueError, "drawdown"):
            verify.summary(stats, days, [trade(35)], "all")

    def test_forecasts_replay_inclusive_hurdle_and_blocked_clocks(self):
        calendar = [dict(date=DAY, decisions=3, minutes=39, chain="")]
        rows = [
            dict.fromkeys(verify.FORECASTS, "0")
            | dict(
                date=DAY,
                time=verify.clock(t),
                action="0",
                risk="0.1",
                book="0",
                status=status,
                realized_gross="0",
                Quick_long=value,
            )
            for t, status, value in [(35, "below", "0.99"), (37, "time", "1"), (39, "blocked", "1")]
        ]
        report = dict(
            stats=dict(opportunities=2, decisions=3, coverage=3 / 171),
            bands=[
                dict(lower=0, upper=1, count=1, mean_predicted_net=0.99, mean_realized_gross=0),
                dict(lower=1, upper=5, count=2, mean_predicted_net=1.0, mean_realized_gross=0),
            ],
        )
        self.assertEqual(verify.decisions(iter(rows), calendar, [trade(37)], report), 3)
        for index, change in [
            (0, dict(Timed_short="nan")),
            (0, dict(action="2")),
            (1, dict(Quick_long="1.1")),
            (2, dict(status="below")),
        ]:
            bad = rows.copy()
            bad[index] = bad[index] | change
            with self.assertRaises(ValueError):
                verify.decisions(iter(bad), calendar, [trade(37)], report)

    def test_snapshots_keep_unmatched_minute_cash_separate(self):
        rows = [
            dict(status="matched", minute_net="1", snapshot_net="3", difference="2", reason="time"),
            dict(status="outside_window", minute_net="8"),
        ]
        stats = dict(
            scheduled=2,
            in_window=1,
            matched=1,
            unmatched=1,
            coverage=0.5,
            window_coverage=1.0,
            statuses={"matched": 1, "outside_window": 1},
            exits={"time": 1},
            minute_net=1,
            snapshot_net=3,
            difference=2,
            unmatched_minute_net=8,
        )
        verify.snapshot_summary(stats, rows)
        with self.assertRaisesRegex(ValueError, "minute_net"):
            verify.snapshot_summary(stats | dict(minute_net=9), rows)
