import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m2_pullback import RESERVE, simulate

DAY = "2022-01-03"


def candidate(s=0, fade=False, ranked=True, width=3.0):
    base = dict(
        date=DAY,
        s=s,
        mark=5000,
        kind="failure",
        source="cash_low",
        level=4999,
        target=None,
        horizon=2700,
        risk=width * 5,
        reason="time",
        entry=1,
        gross=123456,
        exit=99999,
    )
    return dict(
        date=DAY,
        s=s,
        mark=5000,
        scores={"two": dict(ranked=ranked, net=-2.5, rank=-0.15, fade=fade, eligible=False)},
        follow=dict(base, side=1, stop=5000 - width),
        fade=dict(base, side=-1, stop=5000 + width),
    )


@unittest.skipUnless(RESEARCH, "requires research dependencies")
class Pullback(unittest.TestCase):
    def replay(self, rows, times, prices):
        saved = deepcopy(rows)
        tape = np.column_stack(
            (times, prices, np.full(len(times), 15000), np.full((len(times), 2), np.nan))
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            np.save(folder / (DAY + ".npy"), tape)
            result = simulate(rows, folder)
        self.assertEqual(saved, rows)
        return result

    def test_committed_market_entry_cannot_skip_adverse_fill(self):
        # Adverse move at +3s precedes activation. Repeated price at +6s
        # does not constitute a new test. The +12s test reclaims at +18s.
        relative = [0, -1, -1, -0.75, -1, -0.75, -0.5, -3, -4, -5]
        for fade in (True, False):
            d = -1 if fade else 1
            prices = [5000 + d * x for x in relative]
            (trade,) = self.replay([candidate(fade=fade)], range(0, 30, 3), prices)
            self.assertEqual((trade["s"], trade["side"], trade["fade"]), (0, d, fade))
            self.assertEqual((trade["entry_s"], trade["entry"]), (24, 5000 - 4 * d))
            self.assertEqual((trade["exit_s"], trade["reason"]), (27, "stop"))
            self.assertEqual((trade["gross"], trade["cost"], trade["net"]), (-5, 3.72, -8.72))
            self.assertEqual(trade["expected"], -2.5)

    def test_round_up_quarter_risk_and_expire(self):
        # A 2.25-point width requires 0.75 points of retreat. Half a
        # point is insufficient. Reclaim after expiry cannot enter either.
        times = np.arange(0, 141, 3)
        prices = np.full(len(times), 5000.0)
        prices[2] = 4999.5
        prices[41:43] = 4999.25
        (trade,) = self.replay([candidate(width=2.25)], times, prices)
        self.assertEqual((trade["reason"], trade["exit_s"]), ("cancel", 126))
        self.assertNotIn("entry_s", trade)
        self.assertEqual(trade["net"], 0)

    def test_stop_gap_and_jump_while_waiting(self):
        for times, prices, end in [
            ([0, 6, 9], [5000, 4999, 4997], 9),
            ([0, 6, 18], [5000, 4999, 5000], 17),
            ([0, 6, 9], [5000, 4999, 5030], 9),
            ([0], [5000], 11),
        ]:
            (trade,) = self.replay([candidate()], times, prices)
            self.assertEqual((trade["reason"], trade["exit_s"]), ("cancel", end))

    def test_preserves_exposure_if_exit_missing(self):
        (trade,) = self.replay([candidate()], [0, 6, 9, 15], [5000, 4999, 4999.5, 5001])
        self.assertEqual((trade["reason"], trade["entry_s"]), ("unresolved", 15))
        self.assertNotIn("net", trade)

    def test_ranking_pending_and_attempt_budget(self):
        rows = [candidate(s) for s in (0, 10, 200, 400, 600, 800, 1000)]
        rows.insert(2, candidate(150, ranked=False))
        times = np.arange(0, 1200, 5)
        ledger = self.replay(rows, times, np.full(len(times), 5000.0))
        self.assertEqual([t["s"] for t in ledger], [0, 200, 400, 600, 800])
        self.assertTrue(all(t["reason"] == "cancel" for t in ledger))

    def test_end_of_segment_reservation(self):
        s = 80100 - RESERVE
        self.assertEqual(RESERVE, 162)
        self.assertEqual(self.replay([candidate(s + 1)], [s + 1], [5000]), [])
        # Reclaim exactly at the deadline followed by entry and time exit.
        times = np.arange(s, s + 145, 3)
        prices = np.full(len(times), 5000.0)
        prices[41] = 4999
        (trade,) = self.replay([candidate(s)], times, prices)
        self.assertEqual(trade["entry_s"], s + 132)
        self.assertEqual((trade["reason"], trade["exit_s"]), ("time", s + 144))

    def test_bad_input(self):
        with self.assertRaisesRegex(ValueError, "chronological"):
            self.replay([candidate(), candidate()], [0], [5000])
        with self.assertRaisesRegex(ValueError, "match"):
            self.replay([candidate()], [0], [4998])
        bad = candidate()
        bad["follow"]["risk"] = 99
        with self.assertRaisesRegex(ValueError, "Invalid paired"):
            self.replay([bad], [0], [5000])


if __name__ == "__main__":
    unittest.main()
