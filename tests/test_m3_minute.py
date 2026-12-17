import unittest

from quant.m3_levels import Zone
from tools.m3_minute import classify, compare, focus, replay, summarize


def level(name, price, score):
    return Zone(name, price, price - 0.5, price + 0.5, ((name, price),), score)


def rows(start=120):
    warmup = [(m, 5000, 5001, 4999, 5000, 50) for m in range(start, start + 20)]
    response = [(start + 20, 5000, 5001, 4999.75, 4999.75, 200)]
    # Every subsequent candle visits both sides. There is only one open trial.
    path = [
        (start + 21 + i, 5000, 5004, 4996, c, 100)
        for i, c in enumerate([5002, 5000, 5000, 5000, 5000, 5001])
    ]
    return warmup + response + path


class MinuteTests(unittest.TestCase):
    def test_focus_precedes_touch_and_breaks_ties_by_distance_then_name(self):
        weak = level("weak", 4999, 2.5)
        near = level("near", 5001, 3)
        far = level("far", 5003.5, 4)
        outside = level("outside", 5003.75, 5)
        tie = level("alpha", 4999, 3)
        self.assertIsNone(focus([weak, outside], 5000, 2))
        self.assertEqual(focus([weak, near, far, outside], 5000, 2), (far, -1))
        self.assertEqual(focus([near, tie], 5000, 2), (tie, 1))
        self.assertEqual(focus([far, level("other", 4998, 4)], 5000, 2)[1], 1)

    def test_rejection_and_acceptance_are_directional_and_require_an_open_outside(self):
        z = level("level", 5000, 5)
        for side in (1, -1):
            choice = z, side
            o = 5000 + side
            reject = classify(choice, 100, o, 5002, 4998, o)
            accept = classify(choice, 100, o, 5002, 4998, 5000 - side)
            self.assertEqual((reject.kind, reject.side), ("rejection", side))
            self.assertEqual((accept.kind, accept.side), ("acceptance", -side))
            self.assertIsNone(classify(choice, 100, 5000, 5002, 4998, o))
            self.assertIsNone(classify(choice, 100, o, 5002, 4998, 5000 + side * 0.5))
            self.assertIsNone(classify(choice, 100, o, o, o, o))

    def test_one_minute_delay_and_five_minute_hold(self):
        n, trials = replay(rows())
        self.assertEqual((n, len(trials)), (27, 1))
        t = trials[0]
        self.assertEqual(t.key(), (140, "rejection", -1))
        self.assertEqual((t.entry, t.exit), (5002, 5001))
        self.assertEqual(t.gross_cents(), 500)
        self.assertEqual(summarize(trials)["net"], 1.28)
        other = rows()
        other[-1] = (146, 5000, 5005, 4997, 5004, 100)
        changed = replay(other)
        comparison = compare({"day": (n, trials)}, {"day": changed})
        self.assertEqual(comparison["same_date_minute_type_direction"], 1)
        self.assertEqual(comparison["also_same_primary_and_price"], 1)
        self.assertEqual(comparison["also_same_net"], 0)

    def test_feed_loss_never_supplies_a_fill(self):
        for skip, key in ((21, "cancelled"), (23, "unresolved"), (26, "unresolved")):
            bars = rows()
            del bars[skip]
            _, trials = replay(bars)
            report = summarize(trials)
            self.assertEqual((report["trades"], report[key]), (0, 1))
            self.assertIsNone(report["mean_net"])

    def test_known_break_prevents_an_entry_with_no_room_to_finish(self):
        self.assertEqual(len(replay(rows(1335 - 27))[1]), 1)
        self.assertEqual(len(replay(rows(1335 - 26))[1]), 0)
        self.assertEqual(len(replay(rows(1380 - 27))[1]), 1)
