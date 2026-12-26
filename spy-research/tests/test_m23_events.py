"""Auction-range sweeps, observed response clocks and feature cutoffs on synthetic ES."""

import unittest
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m23_events import COLUMNS, CUTOFF, FEATURES, TERMINAL, _range, _route, _watch, events
    from tests.test_m12_swing import DAY


def tape(prices, *, last=60000, d=1):
    t = np.arange(50400, last + 1, 3)
    x = -(np.arange(len(t)) % 2)
    for s, ticks in prices.items():
        x[t == s] = ticks
    return np.column_stack((t, 5000 + d * x / 4))


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class AuctionRanges(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.data = Path(root.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def events(self, raw):
        frame = events(DAY, raw, self.data)
        counts = frame.attrs["counts"]
        self.assertEqual(sum(counts[k] for k in TERMINAL), 4)
        self.assertEqual(counts["events"], len(frame))
        self.assertEqual(counts["follow"] + counts["fade"], len(frame))
        self.assertEqual(counts["classified"], len(frame) + counts["neutral"] + counts["collision"])
        return frame

    def test_half_open_levels_first_jump_and_rule_orientation(self):
        for final, recommendation in ((2, 1), (-2, -1)):
            path = {55800: 2, 55818: 5, 55860: final}
            up, down = [self.events(tape(path, d=d)) for d in (1, -1)]
            self.assertEqual(up.s.tolist(), [55860])
            self.assertEqual(up.rule.tolist(), [recommendation])
            self.assertEqual(down.rule.tolist(), [-recommendation])
            self.assertEqual((up.d.iat[0], down.d.iat[0]), (1, -1))
            x = up.iloc[0]
            self.assertEqual((x.level_tick, x.high_tick, x.low_tick), (20000, 20000, 19999))
            self.assertEqual((x.atr_ticks, x.band, x.r), (2, 2, 12))
            self.assertEqual((x.freeze_s, x.sweep_s, x.sweep_mark), (55800, 55800, 20002))
            self.assertEqual((x.f_sweep_depth, x.f_depth, x.f_follow), (1, 1, recommendation))
            self.assertEqual((x.kind, x.quality), ("pre", "unverified"))
            self.assertEqual(x.f_value_ok, 0)
            pd.testing.assert_frame_equal(up[FEATURES], down[FEATURES], check_exact=True)

    def test_neutral_or_stale_first_response_consumes_the_level(self):
        raw = tape({55800: 2, 55860: 1, 55863: 3, 55923: 4})
        x = self.events(raw)
        self.assertTrue(x.empty)
        self.assertEqual(x.attrs["counts"]["neutral"], 1)
        raw[(raw[:, 0] > 55800) & (raw[:, 0] <= 55860), 1] = 5000.50
        y = self.events(raw)
        self.assertTrue(y.empty)
        self.assertEqual(y.attrs["counts"]["response_quality"], 1)

    def test_atr_trim_tick_rounding_and_freeze(self):
        raw = tape({}, last=57000)
        t = raw[:, 0]
        # Nineteen steady 7-tick ranges and a single outlier in the final minute.
        raw[:, 1] = 5000 + (np.arange(len(t)) % 2) * 7 / 4
        raw[t == 55794, 1] = 5004.0
        raw[t == 55800, 1] = 5004.75
        raw[t == 55803, 1] = 5005.0
        raw[t == 55863, 1] = 5005.0
        x = self.events(raw).iloc[0]
        self.assertEqual((x.atr_ticks, x.band, x.r), (7, 4, 14))
        self.assertEqual((x.level_tick, x.sweep_s, x.s), (20016, 55803, 55863))

    def test_freshness_tolerance_and_first_mark_after_wait(self):
        t = np.array([109, 197, 201])
        start = np.zeros_like(t)
        atr = np.ones_like(t)
        self.assertEqual(_range(t, start, atr, 100, 200), (None, 0, 2))
        t[0] += 1
        self.assertEqual(_range(t, start, atr, 100, 200)[0], "range_missing")
        t[0] -= 1
        t[2] += 9
        self.assertEqual(_range(t, start, atr, 100, 200)[0], "range_missing")
        t = np.array([55800, 55859, 55869, 55872])
        p = np.array([102, 102, 99, 102])
        self.assertEqual(_watch(t, p, 0, 4, 1, 100, 2), (None, 0, 2))
        t[2] += 1
        self.assertEqual(_watch(t, p, 0, 4, 1, 100, 2)[0], "response_missing")

    def test_interruptions_and_missing_tail_retain_distinct_reasons(self):
        raw = tape({55800: 2, 55860: 2})
        missing = self.events(raw[raw[:, 0] < 55860])
        self.assertEqual(missing.attrs["counts"]["response_tail"], 1)
        self.assertEqual(missing.attrs["counts"]["watch_tail"], 1)
        gap = self.events(raw[(raw[:, 0] <= 55800) | (raw[:, 0] >= 55812)])
        self.assertTrue(gap.empty)
        self.assertEqual(gap.attrs["counts"]["response_interrupted"], 1)
        self.assertEqual(gap.attrs["counts"]["watch_interrupted"], 1)
        interrupted = self.events(raw[(raw[:, 0] <= 53520) | (raw[:, 0] >= 53532)])
        self.assertEqual(interrupted.attrs["counts"]["range_interrupted"], 2)
        empty = self.events(np.empty((0, 2)))
        self.assertEqual(empty.columns.tolist(), COLUMNS)
        self.assertEqual(empty.attrs["counts"]["range_missing"], 4)
        raw[-1, 0] = 82800
        with self.assertRaises(ValueError):
            self.events(raw)

    def test_collision_priority_and_runway(self):
        x = self.events(tape({57600: 2, 57660: 2, 57720: 3, 57780: 3}))
        self.assertEqual(x.s.tolist(), [57660])
        self.assertEqual((x.kind.iat[0], x.collision.iat[0]), ("open", 1))
        self.assertEqual(x.attrs["counts"]["collision"], 1)
        rows = [
            dict(s=2, d=d, kind=k, rule=d, collision=0) for d in (-1, 1) for k in ("pre", "open")
        ]
        (winner,) = _route(rows, Counter())
        self.assertEqual((winner["kind"], winner["d"], winner["collision"]), ("open", 1, 3))
        ontime = self.events(tape({CUTOFF - 60: 2, CUTOFF: -2}, last=79200))
        self.assertEqual(ontime.s.tolist(), [CUTOFF])
        late = self.events(tape({CUTOFF - 57: 2, CUTOFF + 3: -2}, last=79200))
        self.assertTrue(late.empty)
        self.assertEqual(late.attrs["counts"]["late"], 2)
        self.assertEqual(late.attrs["counts"]["no_sweep"], 2)

    def test_every_decision_matches_price_and_publication_prefix(self):
        t = np.arange(49980, 79300, 3)
        p = 5000 + np.cumsum(np.random.default_rng(2121).integers(-3, 4, len(t))) / 4
        raw = np.column_stack((t, p))
        labels = t // 60
        bars = []
        for m in np.unique(labels):
            q = p[labels == m]
            bars.append([m, q[0], q.max(), q.min(), q[-1], m + 100])
        bars = np.asarray(bars)
        file = self.data / "m3bars" / (DAY + ".npy")
        file.parent.mkdir()
        np.save(file, bars)
        full = self.events(raw)
        self.assertEqual(set(full.kind), {"pre", "open"})
        self.assertTrue(full.f_value_ok.all())
        self.assertTrue(full[FEATURES].abs().le(4).all().all())
        for s in full.s:
            np.save(file, bars[bars[:, 0] < (s - 2) // 60])
            now = self.events(raw[t <= s])
            before = self.events(raw[t < s])
            pd.testing.assert_frame_equal(now, full[full.s <= s], check_exact=True)
            self.assertEqual(len(before) + 1, len(now))
