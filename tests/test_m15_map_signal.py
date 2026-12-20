"""Prospective map decisions on deterministic quotes. No archive or broker."""

import unittest

from quant.m15_map_signal import detect

LEVELS = [4980, 5000, 5020]


def quotes(path, direction=1, warmup=30):
    return [
        dict(s=55800 + i, es=5000 + direction * offset, bid=5000, ask=5000.25)
        for i, offset in enumerate([-3] * warmup + path)
    ]


class MapWatch(unittest.TestCase):
    def test_mirrored_rejection_and_first_defended_retest(self):
        for d in (1, -1):
            for path, side, kind in (([-1, -2], -d, "reject"), ([-1, 2, 1, 2], d, "hold")):
                tape = quotes(path, d)
                signal = detect(tape, LEVELS)
                self.assertEqual((signal["status"], signal["kind"]), ("signal", kind))
                self.assertEqual(signal["s"], tape[-1]["s"])
                self.assertEqual((signal["armed_s"], signal["approach"]), (55800, d))
                self.assertEqual(signal["contact_s"], 55830)
                self.assertEqual(signal["break_s"], 55831 if kind == "hold" else None)
                self.assertEqual(signal["retest_s"], 55832 if kind == "hold" else None)
                self.assertEqual((signal["level"], signal["side"]), (5000, side))
                self.assertEqual((signal["room"], signal["target"]), (18, 5000 + 20 * side))
                self.assertEqual(signal["stop"], 5000 - side)
                self.assertEqual(signal["pace"], 2 if kind == "reject" else 5)

    def test_contact_and_retest_require_distinct_observations(self):
        for path, state in (
            ([], "no_contact"),
            ([-1.25, -2], "no_contact"),
            ([-1, 1.75], "await_reaction"),
            ([2, 3, 1.25, 3], "await_retest"),
            ([2, 1, 1.75], "await_hold"),
            ([2, -1], "invalidated"),
            ([2, 0, -1], "invalidated"),
            ([20], "target_reached"),
            ([2, 20, 1, 2], "target_reached"),
            ([-1, -20], "target_reached"),
        ):
            self.assertEqual(detect(quotes(path), LEVELS)["status"], state)
        # Starting inside the band provides no direction. A subsequent
        # departure and fresh return establishes an approach from above.
        tape = quotes([0] * 30 + [2, 0, 2], warmup=0)
        signal = detect(tape, LEVELS)
        self.assertEqual((signal["side"], signal["kind"]), (1, "reject"))

    def test_first_terminal_decision_is_immutable(self):
        for path in ([-1, -2], [2, 1, 2], [2, -1], [20]):
            tape = quotes(path)
            result = detect(tape, LEVELS)
            self.assertIsNotNone(result["s"])
            self.assertEqual(detect(quotes(path + [-1, -2, 2, 1, 2]), LEVELS), result)
            self.assertEqual(detect(tape + [None], LEVELS), result)
            for length in range(len(tape)):
                self.assertIsNone(detect(tape[:length], LEVELS)["s"])
        self.assertEqual(detect(quotes([-1, -2] * 20, warmup=28), LEVELS)["status"], "warmup")

    def test_room_spread_and_prior_range_are_available_at_decision(self):
        # Two points of prior movement and 2.5 of room. Cost exactly equal
        # to the remaining 0.5 point fails. A lower cost passes.
        levels = [4995.5, 5000, 5020]
        tape = quotes([-1, -2], warmup=29)
        declined = detect(tape, levels, fee=1.25)
        self.assertEqual(declined["status"], "room")
        self.assertEqual(declined["room"], declined["required_room"])
        self.assertEqual(detect(tape, levels)["status"], "signal")
        tape[-1]["ask"] += 0.25
        self.assertEqual(detect(tape, levels)["status"], "room")
        # A large change at the decision mark changes room, not prior range.
        signal = detect(quotes([-1, -9]), LEVELS)
        self.assertEqual((signal["room"], signal["pace"]), (11, 2))
        # The 31st earlier observation cannot affect the 30-second range.
        tape = quotes([-1, -2])
        tape[0]["es"] = 4950
        self.assertEqual(detect(tape, LEVELS)["pace"], 2)
        tape[1]["es"] = 4950
        self.assertEqual(detect(tape, LEVELS)["status"], "room")

    def test_bad_clocks_levels_and_quotes(self):
        for levels in ([4990, 4990, 5005], [5001, 5000, 5020], [4990, 5000, 5020.1]):
            with self.assertRaises(ValueError):
                detect([], levels)
        for change in (
            dict(s=55801),
            dict(s=55804),
            dict(s=55802.5),
            dict(es=5000.125),
            dict(bid=5001),
            dict(ask=float("nan")),
        ):
            tape = quotes([-1, -2])
            tape[2].update(change)
            with self.assertRaises(ValueError):
                detect(tape, LEVELS)
        with self.assertRaises(ValueError):
            detect([], LEVELS, fee=-1)
