"""Decision logs on fresh frames, with no effect on placement or settlement."""

import json
import unittest
from dataclasses import replace

from quant.m19 import Frame, Signal, Watch
from quant.m19_context import describe
from quant.m19_signal import decide


def sample():
    watch = Watch("2026-07-08", 2001, 1, 100, 8)
    tape = [Frame(i, 90, 2, 89, 90, 1, 2) for i in range(101, 2001)]
    tape[1600] = Frame(1701, 98, 4)
    tape[1601] = Frame(1702, 102, 5)
    tape[1602] = Frame(1703, 91, 8)
    tape.extend(
        [
            Frame(2001, 99, 2, 98, 99, 3, 2),
            Frame(2002, 92, 4, 91, 92, 1, 3),
            Frame(2003, 90, 5),
            Frame(2004, 94, 6, 94, 95, 3, 1),
        ]
    )
    return watch, tape


class Context(unittest.TestCase):
    def test_measured_response_and_liquidation_geometry(self):
        watch, frames = sample()
        s = decide(watch, frames)
        self.assertTrue(s.confirmed)
        result = describe(watch, s, frames)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["asof_s"], 2004)
        self.assertEqual(result["reaction"]["unearned_ticks"], 2)
        self.assertEqual(result["reaction"]["rebound_ticks"], 4)
        self.assertEqual(result["reaction"]["overshoot_ticks"], 2)
        self.assertEqual(result["reaction"]["signed_depth_change"], 1.0)
        self.assertEqual(result["mes"]["entry_room_ticks"], 5)
        self.assertEqual(result["mes"]["room_after_confirmation_ticks"], 5)
        self.assertEqual(result["mes"]["liquidation_from_adverse_ticks"], 2)
        self.assertEqual(result["mes"]["signed_depth_imbalance"], 0.5)
        bar = result["short_bar"]
        self.assertEqual((bar["open"], bar["close"], bar["upper_wick_ticks"]), (90, 94, 5))
        self.assertEqual(bar["volume"], 129)
        self.assertAlmostEqual(bar["volume_vs_previous_five"], 129 * 5 / 611)
        self.assertEqual(result["averages"]["sma_5m"]["price"], 91)
        self.assertEqual(result["averages"]["sma_15m"]["price"], 90)
        prior = result["previous_response"]
        self.assertEqual(prior["observed_seconds"], 1800)
        self.assertEqual(prior["completed"], 1)
        self.assertTrue(prior["last"]["crossed_and_closed_inside"])
        self.assertEqual(prior["last"]["max_through_ticks"], 2)
        self.assertEqual(prior["last"]["volume"], 17)
        self.assertEqual(prior["last"]["seconds_since_retreat"], 298)

    def test_mirror_reverses_raw_tick_prices_preserving_directional_inputs(self):
        watch, frames = sample()
        original = describe(watch, decide(watch, frames), frames)
        flipped = replace(watch, d=-1)
        reverse = [
            Frame(
                f.s,
                200 - f.es,
                f.volume,
                200 - f.ask if f.ask else None,
                200 - f.bid if f.bid else None,
                f.ask_size,
                f.bid_size,
            )
            for f in frames
        ]
        mirrored = describe(flipped, decide(flipped, reverse), reverse)
        for k in ("unearned_ticks", "rebound_ticks", "signed_depth_change"):
            self.assertEqual(original["reaction"][k], mirrored["reaction"][k])
        for k in (
            "width_ticks",
            "signed_depth_imbalance",
            "entry_room_ticks",
            "room_after_confirmation_ticks",
        ):
            self.assertEqual(original["mes"][k], mirrored["mes"][k])
        self.assertEqual(
            original["short_bar"]["upper_wick_ticks"], mirrored["short_bar"]["lower_wick_ticks"]
        )
        self.assertTrue(mirrored["previous_response"]["last"]["crossed_and_closed_inside"])

    def test_missing_data_does_not_permit_price_or_depth_carry(self):
        watch, tape = sample()
        tape[-6] = Frame(tape[-6].s)
        tape[-1] = Frame(2004, 94)
        signal = decide(watch, tape)
        self.assertEqual(signal.status, "missing")
        data = describe(watch, signal, tape)
        self.assertEqual(data["asof_s"], 2004)
        self.assertIsNone(data["mes"])
        self.assertIsNone(data["short_bar"])
        self.assertIsNone(data["averages"]["sma_5m"]["price"])
        self.assertEqual(data["previous_response"]["observed_seconds"], 1)
        self.assertIsNone(data["reaction"]["bar"]["volume"])
        self.assertIsNone(data["reaction"]["signed_depth_change"])
        tape[-2] = Frame(2003)
        with self.assertRaises(ValueError):
            describe(watch, signal, tape)

    def test_later_frames_cannot_change_the_log(self):
        watch, tape = sample()
        signal = decide(watch, tape)
        info = describe(watch, signal, tape)
        tape.extend([Frame(2005, 105, 800, 100, 104, 110, 1), Frame(2006)])
        self.assertEqual(info, describe(watch, signal, tape))
        contact = describe(watch, Signal("expired", 2002), tape)
        self.assertEqual(contact, describe(watch, Signal("missing"), tape[:-5]))
        self.assertEqual(contact["asof_s"], watch.s)
        self.assertIsNone(contact["reaction"])

    def test_flat_price_window_and_absent_sizes(self):
        watch = Watch("2026-07-08", 950, 1, 100, 8)
        tape = [Frame(i, 99, volume=1, bid=99, ask=100) for i in range(1, 951)]
        report = describe(watch, Signal("expired"), tape)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["short_bar"]["volume_vs_previous_five"], 1)
        self.assertIsNone(report["short_bar"]["close_location"])
        self.assertIsNone(report["short_bar"]["range_vs_previous_five"])
        self.assertIsNone(report["mes"]["signed_depth_imbalance"])
