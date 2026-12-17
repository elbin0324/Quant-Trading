import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m2_pair import augment, transform


def candidate(d=1, width=1.75):
    return dict(
        date="2020-03-05",
        s=0,
        mark=5000,
        side=d,
        stop=5000 - d * width,
        target=5000 + d * 2 * width,
        kind="rejection",
        source="range_low",
        level=4999,
        horizon=600,
        risk=5 * width,
        features={"side": d, "risk_atr": 2.0},
    )


@unittest.skipUnless(RESEARCH, "requires research dependencies")
class PairTests(unittest.TestCase):
    def test_fresh_decision_uses_no_future_outcome(self):
        for d in (1, -1):
            row = candidate(d)
            old = deepcopy(row)
            for fade in (True, False):
                new = transform(row, fade)
                side = -d if fade else d
                self.assertEqual(new["original_side"], d)
                self.assertEqual(new["side"], side)
                self.assertEqual(new["fade"], fade)
                self.assertEqual(new["features"]["side"], d)
                self.assertEqual(new["risk"], 13.75)
                self.assertEqual(new["stop"], 5000 - side * 2.75)
                self.assertIsNone(new["target"])
                self.assertEqual(new["horizon"], 2700)
                contaminated = dict(row, reason="stop", gross=-200, entry=5010, delayed={})
                self.assertEqual(new, transform(contaminated, fade))
                new["features"]["side"] = 99
                self.assertEqual(row, old)

    def test_signal_cap_and_live_fields(self):
        for width in (8.25, 12):
            row = candidate(width=width)
            row.pop("date")
            action = transform(row, False)
            self.assertNotIn("date", action)
            self.assertEqual(action["risk"], 60)
            self.assertEqual(action["stop"], 4988)
            self.assertLessEqual(action["stop"], row["stop"])
        for row in (candidate(width=12.25), candidate(width=1.3), candidate(width=-1.5)):
            with self.assertRaises(ValueError):
                transform(row, False)
        with self.assertRaises(ValueError):
            transform(dict(candidate(), risk=50), True)

    def pair(self, row, times, prices):
        old = deepcopy(row)
        samples = np.column_stack(
            [times, prices, np.full(len(times), 15000), np.full((len(times), 2), np.nan)]
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            np.save(folder / (row["date"] + ".npy"), samples)
            out = augment([row], folder)[0]
        self.assertEqual(old, row)
        self.assertEqual({k: out[k] for k in row}, row)
        return out["follow"], out["fade"]

    def test_independent_stops_and_uncapped_time_exit(self):
        # Both arms enter at 5000. The long stops at the sample after
        # crossing 4997.25. The short survives well beyond the old target.
        times = np.arange(0, 2716, 3)
        prices = np.full(len(times), 4990.0)
        prices[1::2] += 0.25
        prices[:5] = [5000, 5000, 5000, 4997, 4996]
        follow, fade = self.pair(candidate(), times, prices)
        self.assertEqual((follow["entry_s"], fade["entry_s"]), (6, 6))
        self.assertEqual((follow["exit_s"], follow["reason"]), (12, "stop"))
        self.assertEqual((fade["exit_s"], fade["reason"]), (2706, "time"))
        self.assertEqual(follow["gross"], -20)
        self.assertEqual(fade["gross"], 50)
        self.assertEqual(fade["net"], 46.28)
        self.assertEqual(follow["delayed"]["entry_s"], 12)
        self.assertEqual(follow["delayed"]["exit_s"], 18)
        self.assertEqual(fade["delayed"]["exit_s"], 2712)

    def test_no_screen_on_future_coverage(self):
        a, b = self.pair(candidate(), [0], [5000])
        self.assertEqual(a["reason"], "cancel")
        self.assertEqual(b["reason"], "cancel")
        a, b = self.pair(candidate(), [0, 6], [5000, 5000])
        for action in (a, b):
            self.assertEqual(action["reason"], "unresolved")
            self.assertNotIn("gross", action)
            self.assertEqual(action["delayed"]["reason"], "cancel")
        a, b = self.pair(candidate(), [0, 6, 21], [5000, 5000, 4998])
        self.assertEqual((a["reason"], b["reason"]), ("gap", "gap"))
        self.assertEqual((a["gross"], b["gross"]), (-10, 10))

    def test_mismatched_mark_or_missing_signal_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Signal does not match"):
            self.pair(candidate(), [0], [5001])
        with self.assertRaisesRegex(ValueError, "Signal does not match"):
            self.pair(candidate(), [1], [5000])


if __name__ == "__main__":
    unittest.main()
