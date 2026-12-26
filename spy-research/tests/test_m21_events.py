"""Visit ancestry, admission and strict prefix checks on synthetic ES snapshots."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m15_learn import initial_visits
    from quant.m15_timing import visits
    from quant.m21_events import (
        BASE,
        COLUMNS,
        MEMORY,
        _Level,
        _previous_volume,
        _select,
        _Visit,
        _visits,
        events,
        verify_ancestry,
    )
    from tests.test_m12_swing import DAY, tape
    from tests.test_m13_signal import RETEST, TOUCH


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class RepeatVisits(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def events(self, a):
        return events(DAY, a, self.data)

    def test_frozen_level_and_orientation_on_break_hold_and_reject(self):
        path = RETEST + [5.5, 4, 2.5]
        up, down = [self.events(tape(path, d)) for d in (1, -1)]
        self.assertEqual(up.s.tolist(), [1269, 1281, 1287])
        self.assertEqual(up.d.tolist(), [1, -1, -1])
        self.assertEqual(up.level_d.tolist(), [1, 1, 1])
        self.assertEqual(down.d.tolist(), [-1, 1, 1])
        self.assertEqual(up.ordinal.tolist(), [1, 2, 3])
        self.assertEqual(up.first_s.tolist(), [1269] * 3)
        self.assertEqual(up.confirm_s.tolist(), [1266] * 3)
        self.assertEqual(up.pivot_s.tolist(), [1263] * 3)
        self.assertEqual(up.prior_s.tolist(), [-1, 1269, 1281])
        self.assertEqual(up.prior_d.tolist(), [0, 1, -1])
        self.assertEqual(up.departure_s.tolist(), [-1, 1275, 1284])
        self.assertEqual(up.e_last_outcome.tolist(), [0, 1, -1])
        self.assertEqual(up.e_break_share.tolist(), [0, 1, 0])
        self.assertEqual(up.mark.tolist(), [20015, 20017, 20016])
        self.assertTrue((up.r == 12).all())
        self.assertTrue(up.quality.eq("unverified").all())
        self.assertTrue((up.loc[0, MEMORY] == 0).all())
        self.assertTrue(
            (up[["e_nq_ok", "e_rty_ok", "e_volume_ok", "e_last_volume_ok"]] == 0).all().all()
        )
        pd.testing.assert_frame_equal(up[BASE + MEMORY], down[BASE + MEMORY], check_exact=True)

        rejected = self.events(tape(TOUCH + [2.5, 3.5, 4]))
        self.assertEqual(rejected.d.tolist(), [1, 1])
        self.assertEqual(rejected.e_last_outcome.tolist(), [0, -1])

    def test_v15_first_visits_without_future_path_screen(self):
        rng = np.random.default_rng(211)
        raw = tape(np.cumsum(rng.integers(-4, 5, 7000)) / 4)
        original = initial_visits(visits(DAY, raw, data=self.data))
        actual = self.events(raw)
        first = actual[actual.ordinal == 1].reset_index(drop=True)
        fields = [
            "date",
            "s",
            "d",
            "level",
            "visit",
            "pivot_s",
            "origin_s",
            "excursion",
            "band",
            "current_atr",
            "atr",
            "quality",
        ]
        self.assertGreater(len(original), 2)
        pd.testing.assert_frame_equal(original[fields], first[fields], check_exact=True)
        np.testing.assert_array_equal(actual.r, np.maximum(12, np.ceil(2 * actual.excursion)))
        # A V15 first contact may overshoot the band but must be strictly inside B.
        overshoot = self.events(tape([0, 4, 1, 5.25, 5.5, 4.25]))
        self.assertEqual(overshoot.e_last_in_band.tolist(), [0, 0])
        self.assertEqual(overshoot.ordinal.tolist(), [1, 2])
        self.assertTrue(self.events(tape([0, 4, 1, 5.5])).empty)
        self.assertEqual(self.events(tape(TOUCH)).s.tolist(), [1269])

    def test_price_peer_and_minute_prefix_at_every_visit(self):
        rng = np.random.default_rng(2121)
        raw = tape(np.cumsum(rng.integers(-4, 5, 3000)) / 4, start=55800)
        raw[:, 2:] = [16000, 2000, 18] + np.arange(len(raw))[:, None] % 2 * [1, 0.5, 0.01]
        labels = raw[:, 0] // 60
        bars = []
        for m in np.unique(labels):
            p = raw[labels == m, 1]
            bars.append([m, p[0], p.max(), p.min(), p[-1], m + 100])
        bars = np.array(bars)
        file = self.data / "m3bars" / (DAY + ".npy")
        file.parent.mkdir()
        np.save(file, bars)
        full = self.events(raw)
        self.assertGreater(full.ordinal.max(), 2)
        self.assertTrue(full.e_volume_ok.any() and full.e_last_volume_ok.any())
        self.assertTrue(full.e_nq_ok.any() and full.e_rty_ok.any() and full.e_vix_ok.any())
        self.assertTrue((full.peer_s <= full.s - 6).all())
        self.assertTrue((full.volume_m == (full.s - 2) // 60 - 1).all())
        self.assertTrue((full[BASE + MEMORY].abs() <= 4).all().all())
        self.assertTrue(full.s.is_unique)
        for cutoff in full.s:
            np.save(file, bars[bars[:, 0] < (cutoff - 2) // 60])
            prefix = raw[raw[:, 0] <= cutoff].copy()
            prefix[prefix[:, 0] > cutoff - 6, 2:] = np.nan
            pd.testing.assert_frame_equal(
                self.events(prefix), full[full.s <= cutoff], check_exact=True
            )

    def test_fresh_separation_required_after_a_leap(self):
        w = _Level(1, 1, 0, 0, 0, 4, 0.5)
        for direction in (1, -1):

            def tracked(offsets):
                p = 100 + direction * np.asarray(offsets)
                return list(_visits(w._replace(direction=direction), p, len(p)))

            self.assertEqual(len(tracked([0, 0, -1.75, 0, 1.75, 0])), 1)
            self.assertEqual(len(tracked([0, 0, -2, 1, 0, 0.25])), 1)
            self.assertEqual(len(tracked([0, 0, -2, 2])), 1)
            v = tracked([0, 0, -2, 2, 0])[-1]
            self.assertEqual((v.i, v.departure, v.ordinal, v.d, v.jumps), (4, 2, 2, -direction, 1))
            v = tracked([0, 0, -2, 1, 0, -2, -0.5])[-1]
            self.assertEqual((v.i, v.d, v.jumps), (6, direction, 1))

    def _routing(self, prices, levels, bad=-1):
        def quality(day, raw, indices, **kwargs):
            ok = indices != bad
            return pd.DataFrame(dict(ok=ok, quality=np.where(ok, "aligned", "divergent")))

        p = np.asarray(prices)
        t = 1300 + 3 * np.arange(len(p))
        with patch("quant.m5_quality.assess", quality):
            return list(_select(DAY, None, t, p, np.zeros_like(t), levels, self.data, False))

    def test_failed_departure_check_cannot_retroactively_remove_competitor(self):
        # A's separation at 2 fails validation. This is checked on its next
        # return at 4. B's visit at 3 must have identical references either way.
        a = _Level(1, 1, 0, 0, 0, 4, 0.5)
        b = _Level(3, -1, 0, 2, 2, 4, 0.5)
        prefix = self._routing([100, 100, 98, 98], [a, b], bad=2)
        full = self._routing([100, 100, 98, 98, 100, 98, 100], [a, b], bad=2)
        self.assertEqual(full[:2], prefix)
        self.assertEqual(prefix[1][-1], a)
        self.assertEqual([v.i for v, *_ in full], [1, 3, 5])
        self.assertIsNone(full[-1][-1])

    def test_collision_routing_preserves_losing_visit_and_same_sign_replacement(self):
        a = _Level(1, 1, 0, 0, 0, 4, 0.5)
        b = _Level(3, -1, 0, 0, 0, 4, 0.5)
        rows = self._routing([100, 100, 98, 100, 102, 100], [a, b])
        self.assertEqual([v.i for v, *_ in rows], [1, 3, 5])
        # On the first collision the new seed wins. Later, equal distance is
        # broken by the original sign even though approaches now agree.
        for i, ordinal in ((1, 1), (2, 2)):
            v, _, lost, other = rows[i]
            self.assertEqual((v.level, v.ordinal), (b, ordinal))
            self.assertEqual((lost.level, lost.ordinal, other), (a, ordinal + 1, a))
        replacement = b._replace(direction=1)
        rows = self._routing([100, 100, 98, 100, 102, 100], [a, replacement])
        self.assertEqual([v.level for v, *_ in rows], [a, replacement, replacement])
        self.assertTrue(all(lost is None for _, _, lost, _ in rows))

    def test_prior_volume_only_for_whole_lagged_minutes_and_prior_baseline(self):
        w = _Level(0, 1, 0, 0, 0, 4, 0.5)
        v = _Visit(w, 2, 1, 2, 0, 1, 1)
        matched = np.zeros((30, 5))
        # Contact at 20:30. The 20:00 to 21:00 bar belongs to neither window.
        matched[6:21, 4] = 100
        matched[21, 4] = 5000
        matched[22] = [100, 101, 99, 101, 200]
        early = np.array([1230, 1320, 1321])
        released = np.array([1230, 1320, 1322])
        self.assertEqual(_previous_volume(early, matched, v), (0, 0, 0))
        self.assertEqual(_previous_volume(released, matched, v), (1, 1, 0.5))
        self.assertEqual(_previous_volume(released, matched, v._replace(prior_d=-1)), (1, 1, -0.5))
        matched[22, 4] = 0
        self.assertEqual(_previous_volume(released, matched, v), (0, 0, 0))

    def test_ancestry_verifier_reconstructs_hidden_visit_and_rejects_tampering(self):
        rng = np.random.default_rng(56)
        raw = tape(np.cumsum(rng.integers(-8, 9, 500)) / 4)
        valid = self.events(raw)
        # At second 1560 the losing low's second visit is recorded only in
        # collision metadata. Visit three at 1581 refers to it.
        self.assertEqual(valid.loc[valid.s == 1560, "lost_ordinal"].item(), 2)
        self.assertEqual(valid.loc[valid.s == 1581, "prior_s"].item(), 1560)
        verify_ancestry(valid.iloc[::-1])
        for s, key, value in (
            (1560, "lost_level_d", 1),
            (1560, "lost_ordinal", 3),
            (1560, "lost_first_s", -1),
            (1581, "prior_s", 1536),
            (1581, "band", 7.5),
            (1581, "departure_s", 1581),
            (1581, "mark", 0),
            (1581, "e_repeat", 0),
        ):
            invalid = valid.copy()
            invalid.loc[invalid.s == s, key] = value
            with self.assertRaises(ValueError):
                verify_ancestry(invalid)

    def test_segment_reset_runway_and_invalid_inputs(self):
        gap = tape(RETEST)
        gap[404:, 0] += 8
        self.assertEqual(self.events(gap).ordinal.tolist(), [1])
        stale = tape(TOUCH + [3.75] * 60 + [5.5, 4])
        self.assertEqual(self.events(stale).ordinal.tolist(), [1])
        late = tape(RETEST, start=82800 - 3054)
        self.assertEqual(self.events(late).s.tolist(), [82800 - 1845])
        late[:, 0] += 1
        self.assertTrue(self.events(late).empty)
        self.assertEqual(self.events(np.empty((0, 5))).columns.tolist(), COLUMNS)
        raw = tape(RETEST)
        pd.testing.assert_frame_equal(
            self.events(raw), self.events(np.column_stack((raw, raw[:, 1])))
        )
        for value in (raw[-2, 0], 82800, np.nan):
            invalid = raw.copy()
            invalid[-1, 0] = value
            with self.assertRaises(ValueError):
                self.events(invalid)
