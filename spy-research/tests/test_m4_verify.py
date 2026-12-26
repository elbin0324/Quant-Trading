"""Independent checks with a synthetic MES account and a temporary manifest."""

import json
import tempfile
import unittest
from pathlib import Path

from quant import m4_verify as audit


def trade(s=100.0, **changes):
    return (
        dict(
            date="2025-01-02",
            s=s,
            family="break",
            side=1,
            score=2,
            plan="clock",
            mark=5000,
            stop=4990,
            risk=53.72,
            target=None,
            horizon=3600,
            entry_s=s + 6,
            entry=5000,
            exit_s=s + 9,
            exit=4990,
            reason="stop",
            gross=-50,
            cost=3.72,
            net=-53.72,
            balance=29946.28,
        )
        | changes
    )


def cancel(s):
    return trade(
        s,
        reason="cancel",
        entry=None,
        entry_s=None,
        exit=None,
        gross=0,
        cost=0,
        net=0,
        balance=30000,
    )


class VerifyTests(unittest.TestCase):
    def test_timing_and_cash(self):
        audit.account([trade()])
        for changes in (
            dict(entry_s=105.0),
            dict(exit_s=108.0),
            dict(reason="time"),
            dict(reason="target"),
            dict(risk=52),
            dict(cost=0),
            dict(gross=-51),
            dict(net=-50),
            dict(balance=29946.27),
            dict(score=0),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.account([trade(**changes)])

    def test_session_and_cooldown(self):
        first = trade()
        second = trade(409.0, balance=29892.56)
        audit.account([first, second])
        for preceding in (first, trade(reason="gap")):
            with self.assertRaises(ValueError):
                audit.account([preceding, trade(408.0, balance=29892.56)])
        with self.assertRaises(ValueError):
            audit.account([trade(reason="gap"), second])
        audit.account([trade(reason="gap"), second | {"date": "2025-01-03"}])

    def test_daily_limits(self):
        cancels = [cancel(100.0 + i * 10) for i in range(6)]
        audit.account(cancels[:5])
        with self.assertRaises(ValueError):
            audit.account(cancels)
        fills = [
            trade(100.0 + 400 * i, balance=round(30000 - 53.72 * (i + 1), 2)) for i in range(4)
        ]
        audit.account(fills[:3])
        with self.assertRaises(ValueError):
            audit.account(fills)
        slipped = trade(exit=4950, gross=-250, net=-253.72, balance=29746.28)
        audit.account([slipped])
        with self.assertRaises(ValueError):
            audit.account([slipped, trade(409.0, balance=29692.56)])

    def test_unresolved_and_cancel_do_not_move_cash(self):
        missing = trade(
            reason="unresolved",
            exit_s=80100.0,
            exit=None,
            gross=None,
            cost=0,
            net=None,
            balance=30000,
        )
        rows = [cancel(1.0), missing]
        audit.account(rows)
        stats = dict(
            sessions=3,
            attempts=2,
            n=0,
            unresolved=1,
            active=0,
            gaps=0,
            gross=0,
            cost=0,
            net=0,
            ending=30000,
            drawdown=0,
            hit=None,
            per_fill=None,
            hold=None,
            frequency=0,
            per_day=0,
            worst_day=0,
            net_without_best_day=0,
        )
        audit.totals(rows, stats, "test")
        with self.assertRaises(ValueError):
            audit.totals(rows, stats | {"n": 1}, "test")
        with self.assertRaises(ValueError):
            audit.account([missing | {"net": 0}])

    def test_expanding_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fits").mkdir()
            for i, q in enumerate(audit.HALVES):
                for name, version in audit.VERSIONS.items():
                    path = root / "fits" / f"{q}-{name}.json"
                    fit = dict(
                        asof=q,
                        version=version,
                        n_train=100 + i,
                        trained_through=audit.HALVES[i - 1] if i else "2020-12-30",
                    )
                    path.write_text(json.dumps(fit))
            audit.models(root)
            path.write_text(json.dumps(fit | {"trained_through": q}))
            with self.assertRaisesRegex(ValueError, q):
                audit.models(root)

    def test_release_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fits").mkdir()
            files = audit.REQUIRED | {"report.html"}
            for name in files:
                (root / name).write_bytes(b"test")
            hashes = {name: audit.digest(root / name) for name in files}
            manifest = root / "sha256.json"
            manifest.write_text(json.dumps(hashes))
            audit.manifest(root)
            (root / "report.html").write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "report.html"):
                audit.manifest(root)
            manifest.write_text("{}")
            with self.assertRaisesRegex(ValueError, "coverage"):
                audit.manifest(root)


if __name__ == "__main__":
    unittest.main()
