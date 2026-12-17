"""Synthetic ES streams for the Model 4 reaction sampler."""

import json
import unittest

import numpy as np

from quant.m4_touch import events

LEVEL = 5011
WARM = 21 * 60
LEG = [-3, -2, -1.5, -1, -0.25, 0]
BREAK = [0.75] * 7
REJECT = [-0.75] * 7
RETEST = [1.25, 0.25, 0] + BREAK


def path(offsets, d=1, start=0):
    # A one-point trimmed range before the approach, no earlier touches.
    warm = [-4 + (0, 0.5, -0.5, 0)[s % 60 // 15] for s in range(0, WARM, 3)]
    return np.array(
        [(start + 3 * k, LEVEL + d * v, 16600, 2400, 21, 10) for k, v in enumerate(warm + offsets)],
        dtype=float,
    )


def levels(d=1):
    return (
        ("prior_day_high", LEVEL, 5),
        ("value_poc", LEVEL + d * 4, 4.5),
        ("prior_week_high", LEVEL + d * 8, 5),
    )


def detect(offsets, d=1):
    return list(events(path(offsets, d), {}, levels(d), {}))


class ReactionTests(unittest.TestCase):
    def test_skip_approaches_near_misses_jumps_and_weak_or_late_reactions(self):
        for d in (1, -1):
            for offsets in (
                LEG,
                LEG[:4] + REJECT,  # outside the band
                LEG[:-1] + REJECT,  # edge only
                LEG[:4] + BREAK,  # skipped every tick in the band
                LEG + BREAK[:-1],  # held 15s
                LEG + [0.5] * 7,  # insufficient extension
                LEG + [2.25] * 7,  # too far
                LEG + [0.25, 0] * 44 + BREAK,  # first contact expired
            ):
                self.assertEqual(detect(offsets, d), [])
            a = path(LEG + BREAK, d)
            self.assertEqual(list(events(a, {}, (("test", LEVEL, 3),), {})), [])

    def test_break_retest_and_strong_obstacle_are_symmetric(self):
        for d in (1, -1):
            first, second = detect(LEG + BREAK + RETEST, d)
            self.assertEqual((first["family"], first["s"], first["side"]), ("break", 1296, d))
            self.assertIsNone(first["swing"])
            self.assertEqual(first["next_level"], LEVEL + 7.75 * d)
            self.assertEqual(first["x"]["rival_distance"], 3)
            self.assertEqual(first["x"]["room_atr"], 7)
            self.assertEqual(first["x"]["approach_age"], 12)
            self.assertEqual(first["x"]["touch_age"], 24)
            self.assertEqual(first["x"]["hold_age"], 18)
            self.assertEqual(first["x"]["dwell"], 3)
            self.assertEqual(first["detail"]["touch_mark"], LEVEL - d * 0.25)
            self.assertEqual((second["family"], second["s"], second["side"]), ("retest", 1326, d))
            self.assertEqual(second["swing"], LEVEL)
            self.assertEqual(second["detail"]["break_s"], first["s"])
            self.assertEqual(second["detail"]["retest_s"], 1302)
            self.assertEqual(first["x"].keys(), second["x"].keys())
            for row in (first, second):
                self.assertGreater(d * (row["mark"] - row["price"]), 0)
                self.assertEqual((row["atr"], row["start"]), (1, 0))

    def test_retest_requires_departure_and_actual_return(self):
        for leg in ([0] + BREAK, [1.25, 0.5] + BREAK):
            (row,) = detect(LEG + BREAK + leg)
            self.assertEqual(row["family"], "break")
        (row,) = detect(LEG + BREAK[:-1] + [0.25] + BREAK)
        self.assertEqual(row["s"], 1317)  # in-band quote restarted the hold

    def test_rejection_sweep_and_failure_share_a_side_but_have_distinct_flags(self):
        for d in (1, -1):
            for probe, sweep, failed, swing in (
                ([], 0, 0, 0),
                ([0.5], 1, 0, 0.5),
                (BREAK, 0, 1, 0.75),
            ):
                rows = detect(LEG + probe + REJECT, d)
                self.assertEqual(len(rows), 1 + failed)
                row = rows[-1]
                self.assertEqual((row["family"], row["side"]), ("reject", -d))
                self.assertEqual(row["swing"], LEVEL + d * swing)
                self.assertEqual(row["x"]["direction"], d)
                self.assertEqual((row["x"]["sweep"], row["x"]["failed_break"]), (sweep, failed))

    def test_nearby_repeat_is_suppressed_but_independent_visit_can_qualify(self):
        (first,) = detect(LEG + REJECT + [-3] * 5 + LEG + REJECT)
        self.assertEqual(first["family"], "reject")
        rows = detect(LEG + REJECT + [-3.5, -4, -4.5, -4] * 44 + LEG + REJECT)
        self.assertEqual(sum(e["price"] == LEVEL for e in rows), 2)
        self.assertEqual(len(rows), len({e["s"] for e in rows}))


class CausalTests(unittest.TestCase):
    def test_new_map_cannot_backdate_an_approach(self):
        wall = (LEVEL, LEVEL - 10)
        a = path(LEG + BREAK, start=55800 - WARM)
        (contact,) = events(a, {}, (), {0: wall})
        self.assertEqual(contact["level"], "call_wall")
        self.assertEqual(contact["detail"]["approach_s"], 55800)
        self.assertEqual(contact["x"]["cash"], 1)
        # A wall published only nine seconds before the first contact.
        a[:, 0] -= 3
        self.assertEqual(list(events(a, {}, (), {0: wall})), [])

    def test_future_prices_bars_and_walls_cannot_change_a_signal(self):
        a = path(LEG + BREAK + RETEST, start=55800 - WARM)
        (prefix,) = events(a[: -len(RETEST)], {}, levels(), {})
        bars = {951: (LEVEL - 3, LEVEL + 10, LEVEL - 10, LEVEL + 0.75, 5000)}
        future = {1: (LEVEL, LEVEL - 10)}
        for shock in (5, -5):
            a[prefix["i"] + 1 :, 1] = LEVEL + shock
            a[prefix["i"] + 1 :, 5] = np.nan
            self.assertEqual(next(events(a, bars, levels(), future)), prefix)
        self.assertEqual(prefix["mark"], a[prefix["i"], 1])

    def test_contact_freezes_prior_reactions_before_their_two_followup_minutes(self):
        for m, count in ((18, 1), (19, 0)):
            a = path(LEG + BREAK + RETEST)
            a[a[:, 0] == 60 * m + 15, 1] = LEVEL
            first, second = events(a, {}, levels(), {})
            self.assertEqual(first["detail"]["recent"], second["detail"]["recent"])
            self.assertEqual(first["x"]["mem_count"], count)
            self.assertEqual(second["x"]["mem_count"], count)

    def test_full_and_cash_extremes_share_one_vote(self):
        refs = levels() + (("prior_cash_high", LEVEL, 5),)
        (row,) = events(path(LEG + BREAK), {}, refs, {})
        self.assertEqual((row["x"]["votes"], row["x"]["strength"]), (1, 5))
        self.assertIn(("prior_cash_high", LEVEL), row["detail"]["members"])

    def test_observed_activity_and_explicit_missingness(self):
        a = path(LEG + BREAK)
        (row,) = events(a, {}, levels(), {})
        x = row["x"]
        self.assertEqual((x["approach_eff"], x["reaction_eff"]), (1, 1))
        self.assertEqual((x["approach_vol"], x["reaction_vol"], x["reaction_pace"]), (1, 0.25, 1))
        self.assertEqual((x["vol_source"], x["vol_relative"]), (0, 1))
        (traded,) = events(a, {20: (5007, 5007.5, 5006.5, 5007, 400)}, levels(), {})
        self.assertEqual((traded["x"]["vol_source"], traded["x"]["vol_relative"]), (1, 2))
        a[:, 2:] = np.nan
        (missing,) = events(a, {}, levels(), {})
        self.assertEqual(x.keys(), missing["x"].keys())
        for name in ("approach_vol_known", "reaction_vol_known", "vol_known", "vol_partial_known"):
            self.assertEqual(missing["x"][name], 0)
        json.dumps(missing, allow_nan=False)

    def test_second_ending_at_minute_boundary_keeps_its_own_volume(self):
        # Shift the signal to 1320. The bar that ends there becomes available
        # to the level sampler on the next fresh observation.
        a = path([-4] * 8 + LEG + BREAK)
        a = np.repeat(a, 3, axis=0)
        a[:, 0] = np.arange(1, len(a) + 1)
        # The first beyond-edge print must land at 1302.
        a[1301, 1] = LEVEL + 0.75
        (row,) = events(a, {}, levels(), {}, seconds=True)
        self.assertEqual((row["s"], row["x"]["minute"]), (1320, 21))
        self.assertEqual(row["x"]["vol_pace"], 1)

    def test_gap_jump_stale_break_and_invalid_clock(self):
        a = path(LEG + BREAK)
        gap = a.copy()
        gap[-5:, 0] += 8
        jump = a.copy()
        jump[-5:, 1] += 30
        stale = path(LEG + [0] * 61 + BREAK)
        closed = path(LEG + BREAK, start=80100 - WARM)
        too_late = path(LEG + BREAK, start=79980 - WARM)
        for rows in (gap, jump, stale, closed, too_late):
            self.assertEqual(list(events(rows, {}, levels(), {})), [])
        for column, invalid in ((0, -1), (0, 0.5), (0, 82800), (1, np.nan), (1, LEVEL + 0.1)):
            broken = a.copy()
            broken[-1, column] = invalid
            with self.assertRaises(ValueError):
                list(events(broken, {}, levels(), {}))
