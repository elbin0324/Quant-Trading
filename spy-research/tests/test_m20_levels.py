"""A synthetic ES event tape with no quotes, orders, or model returns."""

import json
import unittest
from dataclasses import replace

from quant.m20 import Packet
from quant.m20_levels import Level, example, study

DAY = "2026-01-15"
A = Level(DAY, "A", 1, 100, 101, 102, 24000, 12, 2, 120)


def trade(s, x, us=100000, size=1, age=1):
    return Packet(s, us, age, "ES", A.pivot + x, size)


def tape(*changes, direction=1):
    return [
        trade(100 + i, direction * x)
        for i, x in enumerate((-20, 0, -12, *changes))
        if x is not None
    ]


def run_level(packets, level=A, through_s=None, *, quiet=()):
    result = study(level.day, packets, [level], through_s or packets[-1].s, verified_quiet=quiet)
    return result["levels"][0]


class LevelTests(unittest.TestCase):
    def test_overlapping_levels_share_prints_but_never_identity(self):
        x = example()
        self.assertEqual(json.loads(json.dumps(x, allow_nan=False)), x)
        a, b = x["levels"]
        self.assertEqual((a["id"], b["id"]), ("A", "B"))
        left, right = a["episodes"], b["episodes"]
        self.assertEqual(
            [e["outcome"] for e in left], ["rejection", "rejection", "break", "hold", "unresolved"]
        )
        self.assertEqual([e["prior_completed"] for e in left], list(range(5)))
        self.assertEqual([e["prior_completed"] for e in right], list(range(4)))
        self.assertEqual([e["candle"]["volume"] for e in left], [30, 21, 90, 38, 6])
        self.assertEqual(left[0]["candle"]["upper_wick_ticks"], 4)
        self.assertEqual(left[2]["candle"]["lower_wick_ticks"], 3)
        self.assertEqual(left[0]["concurrent_ids"], [])
        for x, y in zip(left[1:], right, strict=True):
            self.assertEqual(x["concurrent_ids"], ["B"])
            self.assertEqual(y["concurrent_ids"], ["A"])
            self.assertEqual(x["candle"], y["candle"])
        self.assertEqual((a["status"], a["terminal_s"]), ("expired", 111))
        self.assertEqual((b["status"], b["terminal_s"]), ("absent_unverified", 112))

    def test_no_seed_until_confirmation_and_no_formation_as_visit(self):
        packets = tape(-2, -6)
        self.assertEqual(study(DAY, packets, [A], 101)["levels"], [])
        self.assertEqual(run_level(packets, through_s=102)["episodes"], [])
        first = run_level(packets, through_s=103)["episodes"][0]
        self.assertEqual(first["outcome"], "pending")
        self.assertEqual(first["candle"]["prints"], 1)
        done = run_level(packets)["episodes"][0]
        self.assertEqual(done["outcome"], "rejection")
        self.assertEqual(done["prior_completed"], 0)
        later = packets + [trade(105, 1), trade(106, 7)]
        self.assertEqual(done, run_level(later)["episodes"][0])
        self.assertEqual(run_level(later, through_s=104), run_level(packets))

    def test_formation_uses_final_close_then_visits_use_actual_transactions(self):
        # The hidden +9 print cannot redefine the frozen close at pivot formation.
        packets = [
            trade(100, -20),
            trade(101, 9, 10000),
            trade(101, 0),
            trade(102, 0, 10000),
            trade(102, -12),
        ]
        packets += [
            trade(103, -1),
            trade(103, -6, 200000),
            trade(103, 1, 300000),
            trade(103, 7, 400000),
        ]
        first, second = run_level(packets)["episodes"]
        self.assertEqual((first["outcome"], second["outcome"]), ("rejection", "break"))
        self.assertEqual(first["elapsed_us"], 100000)
        self.assertEqual(first["arrival_s"], second["arrival_s"])
        self.assertLess(first["departure_us"], second["arrival_us"])

    def test_reflections_band_reentry_and_half_excursion_threshold(self):
        for d in (1, -1):
            level = replace(A, direction=d, height_ticks=11)
            packets = tape(-3, -2, 1, -5, 0, -6, -2, 6, 2, -6, direction=d)
            result = run_level(packets, level)
            self.assertEqual(result["departure_ticks"], 6)
            a, b, c = result["episodes"]
            self.assertEqual((a["arrival_s"], a["departure_s"]), (104, 108))
            self.assertEqual(
                (a["outcome"], b["outcome"], c["outcome"]), ("rejection", "break", "failed_break")
            )
            self.assertEqual((a["approach"], b["approach"], c["approach"]), (d, d, -d))
            self.assertEqual((a["through_ticks"], a["retreat_ticks"]), (1, 6))
            self.assertTrue(a["crossed_and_closed_inside"])

    def test_jump_through_is_never_a_visit_or_evidence_of_an_observed_break(self):
        for d in (1, -1):
            level = replace(A, direction=d)
            for end, outcome in ((7, "far_rejection"), (-7, "far_cross")):
                result = run_level(tape(7, 0, end, direction=d), level)
                self.assertEqual(
                    result["jumps"], [dict(s=103, us=100000, approach=d, reason="jump_through")]
                )
                (first,) = result["episodes"]
                self.assertEqual((first["prior_completed"], first["outcome"]), (0, outcome))
            result = run_level(tape(0, -7, 7, 1, 7, direction=d), level)
            self.assertEqual(
                [e["outcome"] for e in result["episodes"]], ["rejection", "far_rejection"]
            )
            # The first jump does not reach the departure threshold.
            self.assertEqual(run_level(tape(4, 1, -7, direction=d), level)["episodes"], [])

    def test_quiet_heartbeat_is_explicit_and_deadlines_advance(self):
        packets = tape(-1, None, -6)
        lost = run_level(packets)
        self.assertEqual((lost["status"], lost["terminal_s"]), ("absent_unverified", 104))
        self.assertEqual(lost["episodes"][0]["outcome"], "unresolved")
        quote = Packet(104, 100000, 1, "MES", 24000, 1, 24001, 1)
        self.assertEqual(run_level(packets[:-1] + [quote, packets[-1]]), lost)
        verified = run_level(packets, quiet={104})
        self.assertEqual(verified["verified_quiet_seconds"], 1)
        e = verified["episodes"][0]
        self.assertEqual(
            (e["outcome"], e["candle"]["prints"], e["elapsed_us"]), ("rejection", 2, 2000000)
        )
        short = run_level(packets, replace(A, expires_s=104), quiet={104})
        self.assertEqual(short["status"], "expired")
        self.assertEqual(short["episodes"][0]["outcome"], "unresolved")
        with self.assertRaisesRegex(ValueError, "quiet"):
            run_level(packets, quiet={103})

    def test_tied_prices_do_not_create_false_volume_or_reaction(self):
        for a, b in ((-5, 0), (0, -5), (0, 7), (7, 0), (-2, 2)):
            packets = tape() + [trade(103, a, size=1000), trade(103, b), trade(104, -7)]
            result = run_level(packets)
            self.assertEqual(result["status"], "ambiguous_receipt")
            self.assertEqual(result["episodes"], [])
        packets = tape(0) + [trade(104, -7), trade(104, -11, size=1000)]
        result = run_level(packets)
        self.assertEqual(result["episodes"][0]["candle"]["volume"], 1)
        self.assertEqual(result["episodes"][0]["outcome"], "unresolved")
        packets = tape(0) + [trade(103, 0, size=2), trade(104, -7)]
        candle = run_level(packets)["episodes"][0]["candle"]
        self.assertTrue(candle["tied_receipts"])
        self.assertEqual((candle["volume"], candle["prints"]), (4, 3))

    def test_blindness_source_and_session_boundaries(self):
        stale = tape() + [trade(103, 0, age=2), trade(104, -6, age=3), trade(105, 0)]
        result = run_level(stale)
        self.assertEqual((result["status"], result["terminal_s"]), ("stale_packet", 104))
        with self.assertRaisesRegex(ValueError, "source order"):
            run_level(tape(0) + [trade(104, -6, age=3)])
        old = replace(
            A, day="2021-06-24", origin_s=80096, pivot_s=80097, confirm_s=80098, expires_s=81002
        )
        packets = [replace(p, s=p.s + 79996) for p in tape(0, -7)]
        result = run_level(packets, old)
        self.assertEqual((result["status"], result["terminal_s"]), ("scheduled_break", 80100))
        self.assertEqual(result["episodes"][0]["outcome"], "unresolved")

    def test_reject_invalid_lineage_and_input(self):
        for fields in (
            dict(pivot_s=100),
            dict(band_ticks=6),
            dict(direction=True),
            dict(expires_s=82800),
        ):
            with self.assertRaises(ValueError):
                replace(A, **fields)
        for packets in (
            [trade(100, -20), trade(102, -12)],
            [trade(100, -20), trade(101, 1), trade(102, -12)],
            tape() + [trade(102, -6, 0)],
        ):
            with self.assertRaises(ValueError):
                run_level(packets)
        with self.assertRaisesRegex(ValueError, "first confirmation"):
            run_level(tape(-12), replace(A, confirm_s=103))
        for x, y in ((-11, -12), (-12, -11)):
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                run_level(tape()[:-1] + [trade(102, x), trade(102, y)])
        for levels in ([A, A], [replace(A, day="2026-01-16")]):
            with self.assertRaises(ValueError):
                study(DAY, tape(), levels, 102)


if __name__ == "__main__":
    unittest.main()
