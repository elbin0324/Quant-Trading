"""Synthetic checks for the standalone Model 3 release verifier."""

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from quant import m3_verify as verify

DAY = "2021-01-04"
CUTS = {("2021-01-01", "full"): -0.2}


def trade(s=100):
    return dict(
        id=f"{DAY}/{s}/quick",
        date=DAY,
        s=s,
        plan="quick",
        side=1,
        family="break",
        level="high",
        price=99,
        mark=100,
        stop=98,
        target=102,
        risk=10,
        risk_pts=2,
        reward_pts=2,
        forecast=-2,
        rank=-0.2,
        threshold=-0.2,
        entry=100,
        entry_s=s + 6,
        exit=102,
        exit_s=s + 16,
        reason="target",
        hold_s=10,
        cost=3.72,
        gross=10,
        net=6.28,
        horizon=120,
        mfe_pts=2,
        mae_pts=0,
    )


class ReleaseVerification(unittest.TestCase):
    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fits").mkdir()
            hashes = {}
            for name in verify.FILES:
                (root / name).write_bytes(b"file")
                hashes[name] = hashlib.sha256(b"file").hexdigest()
            manifest = root / "sha256.json"
            manifest.write_text(json.dumps(hashes))
            verify.manifest(root)
            (root / "report.html").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "report.html"):
                verify.manifest(root)
            manifest.write_text(json.dumps(hashes | {"../outside": "bad"}))
            with self.assertRaisesRegex(ValueError, "coverage"):
                verify.manifest(root)

    def test_training_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fits").mkdir()
            q = verify.QUARTERS[0]
            m = dict(
                version="mes-action-value-3",
                variant="full",
                asof=q,
                trained_through=q,
                fee=3.72,
                target_per_day=2.25,
            )
            (root / "fits" / f"{q}-full.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError, "training cutoff"):
                verify.models(root, {"forecasts": [{}]})

    def test_ranking_and_fills(self):
        verify.ledger("activity", [trade()], [], {DAY}, CUTS)
        verify.ledger("full", [trade() | dict(rank=0.1, forecast=1)], [], {DAY}, CUTS)
        for policy, change in [
            ("full", {}),
            ("activity", dict(threshold=-0.3)),
            ("activity", dict(rank=-0.3, forecast=-3)),
            ("activity", dict(cost=0)),
            ("activity", dict(net=0)),
            ("activity", dict(entry_s=105, hold_s=11)),
            ("delay", {}),
            ("extra", {}),
        ]:
            with self.subTest(policy=policy, change=change), self.assertRaises(ValueError):
                verify.ledger(policy, [trade() | change], [], {DAY}, CUTS)

    def test_daily_limits(self):
        rows = [trade(100 + 316 * i) for i in range(4)]
        verify.ledger("activity", rows[:3], [], {DAY}, CUTS)
        for invalid in (
            rows,
            rows[:2][::-1],
            [trade(), trade(415)],
            [trade() | dict(reason="gap"), trade(500)],
        ):
            with self.assertRaises(ValueError):
                verify.ledger("activity", invalid, [], {DAY}, CUTS)
        canceled = []
        for i in range(5):
            r = trade(10 * i) | dict(
                policy="activity", reason="cancel", exit_s=10 * i + 5, net=0, gross=0, cost=0
            )
            del r["exit"]
            canceled.append(r)
        with self.assertRaisesRegex(ValueError, "limits"):
            verify.ledger("activity", [trade()], canceled, {DAY}, CUTS)

    def test_trace_and_csv(self):
        points = [[100, 100], [106, 100], [116, 102.25]]
        verify.trace(trade(), {"trace": points})
        points[-1][1] = 102
        with self.assertRaisesRegex(ValueError, "target confirmation"):
            verify.trace(trade(), {"trace": points})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            rows = {name: [] for name in verify.POLICIES}
            rows["activity"].append(trade())
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=verify.COLUMNS, extrasaction="ignore")
                writer.writeheader()
                writer.writerow(trade() | {"policy": "activity"})
            verify.compare_csv(path, rows)
            rows["activity"][0]["net"] = 0
            with self.assertRaisesRegex(ValueError, "CSV"):
                verify.compare_csv(path, rows)
