import unittest
from datetime import UTC, datetime
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "exchange_calendars", "threadpoolctl"))
if RESEARCH:
    from quant.m2_eval import simulate, summarize
    from quant.m2_sim import Attempt, Clock, Limits, path, sessions
    from quant.m2_watch import parse


def candidate(s=0, side=1):
    return dict(
        date="2022-01-03",
        s=s,
        mark=5000.0,
        side=side,
        stop=5000 - 2 * side,
        target=5000 + 4 * side,
        risk=10,
        horizon=480,
        kind="retest",
        level=4999.5,
        source="cash_high",
    )


@unittest.skipUnless(RESEARCH, "research extra")
class Simulation(unittest.TestCase):
    def test_trigger_and_mark(self):
        for side in (1, -1):
            a = Attempt(candidate(side=side))
            self.assertIsNone(a.advance(3, 5007))
            self.assertIsNone(a.advance(6, 5000))
            self.assertIsNone(a.advance(9, 5000 + side * 4))
            out = a.advance(12, 5000 + side * 7)
            self.assertEqual((out["entry_s"], out["reason"], out["net"]), (6, "target", 16.28))

    def test_stop_slips(self):
        out = path(candidate(), [0, 6, 8, 9, 10, 11], [5000, 5000, 4998, 4997, 4996, 4994], 0)
        self.assertEqual(
            (out["reason"], out["exit_s"], out["exit"], out["net"]), ("stop", 11, 4994, -33.72)
        )

    def test_prioritize_time(self):
        a = Attempt(candidate() | dict(horizon=5))
        a.advance(6, 5000)
        a.advance(10, 4997)
        self.assertEqual(a.advance(11, 4995)["reason"], "time")
        b = Attempt(candidate() | dict(horizon=5))
        b.advance(6, 5000)
        self.assertEqual(b.advance(11, 5010)["exit"], 5004)

    def test_outages(self):
        r = candidate()
        self.assertEqual(path(r, [0, 11], [5000, 5000], 0)["reason"], "cancel")
        self.assertEqual(path(r, [0, 6], [5000, 5000], 0)["reason"], "unresolved")
        self.assertEqual(path(r, [0, 6, 17], [5000, 5000, 4991], 0)["reason"], "gap")
        self.assertEqual(
            path(candidate(80000), [80000, 80006, 81000], [5000] * 3, 0)["reason"], "unresolved"
        )

    def test_age_timeout(self):
        a = Attempt(candidate())
        for s in range(3, 210, 3):
            self.assertIsNone(a.advance(s, 5000))
        self.assertEqual(a.advance(210, 4998)["reason"], "gap")

    def test_cooldown_and_limits(self):
        guard = Limits()
        guard.record(dict(reason="stop", exit_s=200, net=-75))
        self.assertFalse(guard.allows(799))
        self.assertTrue(guard.allows(800))
        guard.record(dict(reason="time", exit_s=900, net=-25))
        self.assertFalse(guard.allows(1800))
        guard = Limits()
        guard.record(dict(reason="gap", exit_s=0, net=40))
        self.assertFalse(guard.allows(2000))

    def test_clocks(self):
        c = Clock()
        c.tick(5, (5000.0, 19000.0, 2200.0, 18.0))
        c.tick(8)
        self.assertEqual(c.samples, 1)
        c.tick(16)
        self.assertEqual(c.status(), "stale")
        c.tick(17, (5001.0, 19001.0, 2200.0, 18.0))
        self.assertEqual(c.resets, 2)
        with self.assertRaises(ValueError):
            c.tick(17)
        c.tick(80600)
        self.assertEqual(c.status(), "closed")
        self.assertNotIn("2023-07-03", sessions())
        self.assertNotIn("2024-07-03", sessions())
        self.assertIn("2022-01-03", sessions())

    def test_csv(self):
        start = int(datetime(2022, 1, 2, 23, tzinfo=UTC).timestamp())
        s, prices = parse("2022-01-03T14:30:00Z,5000,19600,,", start)
        self.assertEqual(s, 55800)
        self.assertEqual(prices[:2], (5000, 19600))
        for ts in ("2022-01-03T14:30:00", "2022-01-03T14:30:00.5Z"):
            with self.assertRaises(ValueError):
                parse(ts + ",5000,19600,,", start)

    def test_ledger(self):
        e = [
            candidate(t)
            | dict(
                entry_s=t + 6,
                entry=5000,
                exit_s=t + 100,
                exit=5004,
                gross=20,
                cost=3.72,
                net=16.28,
                reason="target",
            )
            for t in (1, 2, 1000, 2000, 3000)
        ]
        ledger = simulate(e, "first", extra=2.5)
        self.assertEqual([t["s"] for t in ledger], [1, 1000, 2000])
        days = {
            "2022-01-03": dict(observed=True, candidates=5),
            "2022-01-04": dict(observed=False, candidates=0),
        }
        agg, daily = summarize(days, ledger, "demo", "2022", "demo")
        self.assertEqual(agg["net"], 41.34)
        self.assertEqual(agg["per_day"], 1.5)
        self.assertEqual(daily[-1]["trades"], 0)
        with self.assertRaises(ValueError):
            simulate(e[::-1], "first")
