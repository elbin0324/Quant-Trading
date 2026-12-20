"""A first sweep is observable before its direction or survival at the later review."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m23_events import CUTOFF
    from quant.m23_events import events as responses
    from quant.m24_events import COLUMNS, TERMINAL, events
    from tests.test_m23_events import DAY, tape


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class OutwardSweeps(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def events(self, raw):
        frame = events(DAY, raw, self.data)
        counts = frame.attrs["counts"]
        self.assertEqual(sum(counts[k] for k in TERMINAL), counts["watches"])
        self.assertEqual(
            counts["swept"], len(frame) + counts["collision"] + counts["sweep_quality"]
        )
        self.assertEqual(frame.columns.tolist(), COLUMNS)
        self.assertTrue(frame.s.eq(frame.sweep_s).all() and frame.mark.eq(frame.sweep_mark).all())
        self.assertTrue(frame.rule.eq(frame.d).all())
        return frame

    def test_first_breach_is_independent_of_a_later_response_or_missing_tail(self):
        prefix = self.events(tape({55800: 2}, last=55800))
        self.assertEqual(prefix.s.tolist(), [55800])
        self.assertEqual(prefix.d.tolist(), [1])
        for mark in (-2, 0, 2):
            raw = tape({55800: 2, 55860: mark})
            response = responses(DAY, raw, self.data)
            self.assertEqual(response.rule.tolist(), [] if not mark else [np.sign(mark)])
            pd.testing.assert_frame_equal(self.events(raw), prefix, check_exact=True)
            gap = raw[(raw[:, 0] <= 55800) | (raw[:, 0] >= 55812)]
            pd.testing.assert_frame_equal(self.events(gap), prefix, check_exact=True)
        stale = tape({55800: 2})
        stale[(stale[:, 0] > 55800) & (stale[:, 0] <= 55860), 1] = 5000.5
        pd.testing.assert_frame_equal(self.events(stale), prefix, check_exact=True)

    def test_quality_screen_stops_at_the_sweep_even_when_another_future_attempt_would_pass(self):
        checked = []

        def screen(day, raw, indices, **kwargs):
            seen = raw[indices, 0].astype(int)
            checked.extend(seen)
            ok = seen != 55800
            return pd.DataFrame(dict(ok=ok, quality=np.where(ok, "aligned", "divergent")))

        with patch("quant.m5_quality.assess", screen):
            frame = self.events(tape({55800: 2, 55860: 2, 55920: 4}))
        self.assertEqual(checked, [55800])
        self.assertTrue(frame.empty)
        self.assertEqual(frame.attrs["counts"]["sweep_quality"], 1)

    def test_only_one_winner_on_sweep_even_when_later_responses_would_be_neutral(self):
        for d in (-1, 1):
            raw = tape({57600: 2, 57660: 0, 57720: 3}, d=d)
            (row,) = self.events(raw).itertuples(index=False)
            self.assertEqual((row.s, row.kind, row.d, row.collision), (57600, "open", d, 1))
            self.assertEqual((row.mark - row.level_tick) * row.d, row.band)
            self.assertEqual((row.atr_ticks, row.band, row.r), (2, 2, 12))

    def test_exact_cutoff_and_no_late_qualification(self):
        ontime = self.events(tape({CUTOFF: -3}, last=79200))
        self.assertEqual(ontime.s.tolist(), [CUTOFF])
        self.assertEqual(ontime.rule.tolist(), [-1])
        late = self.events(tape({CUTOFF + 3: -3}, last=79200))
        self.assertTrue(late.empty)
        self.assertEqual(late.attrs["counts"]["no_sweep"], 4)
        self.assertTrue(self.events(np.empty((0, 2))).empty)
        with self.assertRaises(ValueError):
            self.events(tape({}, last=82800))

    def test_random_walk_matches_its_own_visit_prefixes(self):
        t = np.arange(49980, 79300, 3)
        p = 5000 + np.cumsum(np.random.default_rng(2121).integers(-3, 4, len(t))) / 4
        raw = np.column_stack((t, p))
        full = self.events(raw)
        self.assertEqual(set(full.kind), {"pre", "open"})
        self.assertFalse(full.duplicated(["kind", "d"]).any())
        self.assertTrue(full.s.is_unique)
        for s in full.s:
            pd.testing.assert_frame_equal(
                self.events(raw[t <= s]), full[full.s <= s], check_exact=True
            )
