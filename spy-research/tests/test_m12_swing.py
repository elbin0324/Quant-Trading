"""Swing comparisons and the interruptible second decision on controlled ES tapes."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m12_swing import FEATURES, events
    from tools.m12_swing_check import study

DAY = "2024-04-01"
RET = [0, 2, 1, 1.75]
S = 1269


def tape(path, d=1, start=60, width=0.25):
    """A live 20-minute warmup, then the supplied path sampled every three seconds."""
    offset = np.r_[np.tile([0, -width], 200), path]
    raw = np.full((len(offset), 5), np.nan)
    raw[:, 0] = start + 3 * np.arange(len(offset))
    raw[:, 1] = 5000 + d * offset
    return raw


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Swing(unittest.TestCase):
    def test_prior_attack_against_unconfirmed_live_return_and_orientation(self):
        follow = [0, 0.5, 1, 0.5, 1.5, 1, 2, 1, 0.5, 1.75]
        fade = [0, 2, 1, 1.25, 0.75, 1.5, 1.25, 1.75]
        for path, side in ((follow, 1), (fade, -1), (RET, 0)):
            up, down = (events(DAY, tape(path, d)) for d in (1, -1))
            self.assertEqual(len(up), 1)
            self.assertEqual((up.rule[0], down.rule[0]), (side, -side))
            self.assertEqual((up.d[0], down.d[0]), (1, -1))
            pd.testing.assert_frame_equal(
                up[list(FEATURES)], down[list(FEATURES)], check_exact=True
            )
        # A .75 point return is smaller than the 1 point pivot threshold.
        row = up.iloc[0]
        self.assertEqual((row.s, row.trigger, row.kind), (S, S, "return"))
        self.assertEqual((row.origin_s, row.pivot_s, row.turn_s), (1260, 1263, 1266))
        self.assertEqual((row.g_attack_size, row.g_pullback_size, row.g_return_size), (4, 2, 1.5))
        self.assertEqual((row.level, row.atr, row.band), (5002.0, 0.5, 0.25))
        self.assertEqual((row.g_touch, row.g_through, row.g_decision), (-0.5, 0, 0))

    def test_frozen_scale_and_no_departure_before_required_excursion(self):
        path = [0, 4, 1.25, 3.5, 4, 1, 3.5]
        x = events(DAY, tape(path + [8] * 7, width=2))
        self.assertEqual(x.stage.tolist(), [0, 1])
        self.assertEqual(x.s.tolist(), [1278, 1278])
        self.assertEqual(x.atr.tolist(), [2, 2])
        self.assertEqual(x.band.tolist(), [0.5, 0.5])
        self.assertEqual(x.pivot_s.tolist(), [1263, 1263])  # first of two equal highs
        self.assertEqual(x.turn_s.tolist(), [1275, 1275])

    def test_equal_speed_with_unequal_efficiency_does_not_vote(self):
        # Six ticks in 54s and four ticks in 24s have the same scaled speed.
        path = [0] + [0.5] * 17 + [1.5, 0.25] + [0.75, 0.5] * 3 + [0.75, 1.25]
        x = events(DAY, tape(path))
        self.assertLess(x.g_eff_change[0], 0)
        self.assertEqual((x.g_speed_change[0], x.rule[0]), (0, 0))

    def test_latest_confirmed_level_replaces_older_one_without_rearming(self):
        path = [0, 3, 1, 2.25, 1, 2, 2.75, 2.5, 2.75]
        x = events(DAY, tape(path))
        self.assertEqual(x.level.tolist(), [5001, 5002.25])
        self.assertEqual(x.d.tolist(), [-1, 1])
        self.assertEqual(x.s.tolist(), [1272, 1275])

    def test_age_at_first_return_and_scheduled_close_are_inclusive(self):
        # 600 three-second intervals separate the old high and the return.
        path = [0, 2] + [1, 1.25] * 299 + [1]
        self.assertEqual(len(events(DAY, tape(path + [1.75]))), 1)
        self.assertTrue(events(DAY, tape(path + [1.25, 1.75])).empty)
        for day, end in ((DAY, 82800), ("2020-04-01", 80100)):
            start = end - 1860
            path = [0, 2, 1, 1.25, 1]
            x = events(day, tape(path + [1.75], start=start))
            self.assertEqual(x.s.tolist(), [end - 645])
            self.assertTrue(events(day, tape(path + [1.25, 1.75], start=start)).empty)

    def test_straight_through_is_a_parent_and_counts_towards_the_run(self):
        for d in (1, -1):
            x = events(DAY, tape([0, 2, 1] + [2.5] * 7, d))
            self.assertEqual(x.trigger.tolist(), [S, S + 18])
            self.assertEqual(x.g_through.tolist(), [1, 1])
            self.assertEqual(x.kind.tolist(), ["return", "break"])
            self.assertEqual(x.rule[1], d)
            self.assertEqual(x.g_side_share.tolist(), [0, 1])
            self.assertEqual(x.g_eff[1], 0)

    def test_confirmation_requires_both_elapsed_time_and_count_and_edge_resets(self):
        for offset, edge, vote in ((2.5, 2.25, 1), (1.5, 1.75, -1)):
            for d in (1, -1):
                path = RET + [offset] * 6 + [edge] + [offset] * 7
                x = events(DAY, tape(path, d))
                self.assertEqual(x.trigger.tolist(), [S, S + 42])
                self.assertEqual(x.g_decision.tolist(), [0, vote])
                self.assertEqual(x.rule[1], d * vote)
                raw = tape(RET + [offset] * 5, d)
                raw[-5:, 0] = S + np.array([3, 9, 15, 21, 27])
                self.assertEqual(events(DAY, raw).trigger.tolist(), [S, S + 27])

    def test_timeout_uses_only_observed_marks_and_tie_goes_to_confirmation(self):
        for late in (0, 2):
            raw = tape(RET + [2, 2.25] * 20)
            raw[-1, 0] += late
            x = events(DAY, raw)
            self.assertEqual(x.kind.tolist(), ["return", "timeout"])
            self.assertEqual(x.trigger[1], S + 120 + late)
            self.assertEqual((x.g_band_share[1], x.rule[1]), (1, 0))
            raw[-7:, 1] = 5002.5
            self.assertEqual(events(DAY, raw).kind[1], "timeout" if late else "break")

    def test_gap_jump_stale_and_truncation_keep_the_parent(self):
        parent = events(DAY, tape(RET))
        raw = tape(RET + [2.5] * 7)
        gap = raw.copy()
        gap[-7:, 0] += 8
        for q in (gap, tape(RET + [40] * 7), tape(RET + [2] * 40), raw[:-1]):
            pd.testing.assert_frame_equal(parent, events(DAY, q), check_exact=True)
        for q in (tape([0, 2, 1, 30]), tape([0, 2] + [1] * 60 + [1.75])):
            self.assertTrue(events(DAY, q).empty)
        raw = tape(RET)
        raw[-1, 0] += 8
        self.assertTrue(events(DAY, raw).empty)

    def test_each_random_decision_matches_a_replay_cut_at_its_own_mark(self):
        rng = np.random.default_rng(12026)
        raw = tape(np.cumsum(rng.integers(-2, 3, 1600)) / 4)
        full = events(DAY, raw)
        self.assertGreater(len(full), 5)
        self.assertTrue(np.isfinite(full[list(FEATURES)]).all().all())
        self.assertFalse(full.duplicated(["s", "d", "stage"]).any())
        for cutoff in full.trigger.unique():
            shorter = events(DAY, raw[raw[:, 0] <= cutoff])
            expected = full.loc[full.trigger <= cutoff].reset_index(drop=True)
            pd.testing.assert_frame_equal(shorter, expected, check_exact=True)

    def test_short_and_invalid_tapes(self):
        raw = tape(RET)
        for length in (0, 1, 399):
            self.assertTrue(events(DAY, raw[:length]).empty)
        with self.assertRaises(ValueError):
            events(DAY, raw[:, :2])
        for col, value in ((0, S - 3), (0, S + 0.5), (1, np.nan), (1, 5000.1)):
            broken = raw.copy()
            broken[-1, col] = value
            with self.assertRaises(ValueError):
                events(DAY, broken)

    def test_contrasts_price_rechecks_at_their_own_time_and_preserve_passes(self):
        panel = pd.DataFrame(
            dict(
                date=DAY,
                s=[2000, 2000, 3100, 3100, 4100],
                trigger=[2000, 2021, 3100, 3220, 4100],
                stage=[0, 1, 0, 1, 0],
                d=[1, 1, -1, -1, 1],
                rule=[1, -1, 1, 0, 0],
                kind=["return", "reject", "return", "timeout", "return"],
            )
        )
        for prefix, fee in (("n", 3.72), ("z", 6.22)):
            for side, values in (("long", [5, -5, 10, -5, np.nan]), ("short", [-10, 20, -5, 5, 0])):
                panel[f"{prefix}_{side}_gross"] = values
                panel[f"{prefix}_{side}_net"] = np.array(values) - fee
        result = study(panel)["normal"]["all"]
        self.assertEqual(result["stronger"]["edge"], 7.5)
        self.assertEqual(result["weaker"]["gross"], 10)
        self.assertEqual(result["split_follow"]["missing_pair"], 1)
        self.assertEqual(result["attack_rule"]["gross"], 5)
        self.assertEqual(result["rejection"]["gross"], 20)
        self.assertEqual(result["timeout_follow"]["gross"], 5)
        self.assertEqual(result["confirmation_rule"]["pass_count"], 2)
        self.assertAlmostEqual(result["confirmation_rule"]["net"], (20 - 3.72) / 3)
        with self.assertRaises(ValueError):
            study(panel.iloc[1:])
