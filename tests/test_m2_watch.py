import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant.m2_verify import audit, hashes
from tests.test_m2_sim import RESEARCH, candidate

if RESEARCH:
    from quant.m2_record import HEADER
    from quant.m2_sim import Attempt
    from quant.m2_study import choose
    from quant.m2_watch import Monitor, follow, replay


class AuditTests(unittest.TestCase):
    def test_trade_integrity(self):
        led = "experiment,strategy,date,reason,side,s,entry_s,exit_s,entry,exit,gross,cost,net\n0,a,2022-02-01,time,-1,200,206,208,5000,4998,10,3.72,6.28"
        summary = [dict(name="a", trades=1, net=6.28)]
        audit(csv.DictReader(io.StringIO(led)), summary)
        with self.assertRaises(ValueError):
            audit(csv.DictReader(io.StringIO(led.replace("4998", "4997"))), summary)

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "data").write_text("abc")
            orig = hashes(path)
            (path / "sha256.json").write_text("manifest")
            self.assertEqual(hashes(path), orig)
            (path / "data").write_text("abcd")
            self.assertNotEqual(hashes(path), orig)


@unittest.skipUnless(RESEARCH, "research extra")
class WatchTests(unittest.TestCase):
    def monitor(self, **opts):
        return Monitor("2026-01-13", dict(year=2026, asof="2025-12-31", variant="linear"), **opts)

    def test_invalid_session(self):
        with self.assertRaises(ValueError):
            Monitor("2026-01-13", dict(year=2025, asof="2024-12-31", variant="linear"))
        with self.assertRaises(ValueError):
            self.monitor(activity=True)

    def test_missing_seconds(self):
        m = self.monitor()
        a = replay(m, [(4, (5000, 21000, 2000, 17)), (21, (5001, 21001, 2001, 17))], until=19)
        self.assertEqual([a["watch"], a["age"], m.clock.samples], ["stale", 15, 1])

    def test_unresolved(self):
        m = self.monitor()
        m.pending = Attempt(candidate(80000))
        m.tick(80006, (5000, 19000, 2200, 20))
        m.tick(80100)
        state = m.status()
        self.assertEqual(state["state"], "unresolved")
        self.assertTrue(state["locked"])
        self.assertEqual(state["fills"], 1)

    def test_live_clock_and_late_row(self):
        m = self.monitor()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "data.csv"
            file.write_text(
                HEADER + "\n2026-01-12T23:00:00Z,5010,21000,,\n2026-01-12T23:00:51Z,5000,21000,,\n"
            )
            emitted = []
            from datetime import datetime

            base = int(datetime.fromisoformat("2026-01-12T23:00:00Z").timestamp())
            with (
                patch(
                    "quant.m2_watch.time.time",
                    side_effect=[base + 52.1, base + 52.2, base + 52.3, base + 82800],
                ),
                patch("quant.m2_watch.time.sleep"),
            ):
                follow(m, file, base, emitted.append)
            self.assertEqual(len(emitted), 1)
            self.assertEqual(m.clock.seen, 52)
            self.assertEqual(m.clock.samples, 1)

    def test_selection(self):
        def item(net, fills):
            return (dict(net=net, days=5, trades=fills, typical=1, unresolved=0), None, None)

        table = [item(35, 4), item(12, 4), item(-1, 7), item(-20, 7)]
        self.assertEqual(choose(table, ["a", "b"])[1], "a")
        self.assertEqual(choose(table, ["a", "b"], True)[1], "b")
        self.assertEqual(choose(table[:2], ["a"], True)[1], "activity")
