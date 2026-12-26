"""Closing-window continuous and funded paths on entirely synthetic ES marks."""

import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_paths import paths
    from quant.m25_paths import STATIC, convert

DAY, S, BASE = "2026-01-15", 77380, 24000


def fixture(folder, changes, direction=1, start=S, skip=(), end=1800):
    moves = {i: i % 2 for i in range(0, end + 1, 3) if i not in skip}
    moves.update(changes)
    dt = sorted(moves)
    ticks = [moves[i] for i in dt]
    raw = np.column_stack((np.asarray(dt) + start, (np.asarray(ticks) + BASE) / 4))
    e = pd.DataFrame([dict(date=DAY, s=start, d=direction, r=12, mark=BASE)])
    p = paths(DAY, raw, e.assign(d=direction or 1), horizon=1800)
    file = Path(folder) / "traces.json.gz"
    with gzip.open(file, "wt") as f:
        json.dump([DAY, start, dt, ticks], f)
    return e, p, file


@unittest.skipUnless(RESEARCH, "research extra")
class Closing(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name

    def test_initial_stop_remains_after_hit_of_the_old_profit_target(self):
        for d in (-1, 1):
            v = {15: 40 * d, 21: 37 * d, 27: -13 * d, 33: -26 * d, 39: 6 * d, 1800: 30 * d}
            e, p, file = fixture(self.folder, v, d)
            original = p.copy()
            converted = convert(e, p, file)
            pd.testing.assert_frame_equal(p, original)
            keys = p.columns.difference(STATIC)
            pd.testing.assert_frame_equal(p[keys], converted[keys])
            self.assertTrue(p.loc[p.side == d, "static_reason"].eq("target").all())
            exits = converted[converted.side == d]
            self.assertTrue(exits.static_reason.eq("stop").all())
            self.assertTrue(exits.static_trigger_s.eq(S + 27).all())
            self.assertEqual(exits.static_exit_s.tolist(), [S + 33, S + 39])
            self.assertEqual(exits.static_net.tolist(), [-26 * 125 - 372, 6 * 125 - 622])
            self.assertTrue(converted.endpoint.eq(BASE + 30 * d).all())
            self.assertTrue(converted.endpoint_s.eq(S + 1800).all())

    def test_zero_signal_retains_both_sides_and_no_target(self):
        e, p, file = fixture(self.folder, {15: 40, 1800: 53}, 0)
        converted = convert(e, p.iloc[::-1], file)
        self.assertEqual(converted.index.tolist(), [3, 2, 1, 0])
        self.assertEqual(converted.side.tolist(), [-1, 1, -1, 1])
        self.assertTrue(converted.endpoint.eq(BASE + 53).all())
        long = converted[converted.side == 1]
        self.assertTrue(long.static_reason.eq("time").all())
        self.assertTrue(long.static_exit_s.eq(S + 1800).all())
        self.assertTrue(long.static_gross.eq(53 * 125).all())

    def test_first_mark_after_due_and_deadline_tie(self):
        e, p, file = fixture(self.folder, {1794: -12, 1799: 1, 1809: 3}, start=S + 9, end=1797)
        q = convert(e, p, file)
        self.assertTrue(q.endpoint_s.eq(79198).all())
        self.assertTrue(q.endpoint.eq(BASE + 3).all())
        long = q[q.side == 1]
        self.assertTrue(long.static_trigger_s.eq(S + 9 + 1794).all())
        self.assertTrue(long.static_reason.eq("time").all())
        self.assertTrue(long.static_due_s.eq(S + 9 + 1800).all())
        self.assertTrue(long.static_exit_s.eq(79198).all())

    def test_late_interruption_censors_endpoint_but_cannot_undo_a_sale(self):
        e, p, file = fixture(self.folder, {15: -17, 21: -10}, skip=(1200, 1203, 1206, 1209))
        q = convert(e, p, file)
        self.assertTrue(q[["endpoint", "endpoint_s"]].isna().all().all())
        self.assertTrue(q.loc[q.side == 1, "static_reason"].eq("stop").all())
        self.assertTrue(q.loc[q.side == -1, "static_reason"].eq("gap").all())

    def test_unavailable_tape_distinguishes_held_stop_and_missing_arrival(self):
        for end in (3, 90):
            e, p, file = fixture(self.folder, {}, end=end)
            q = convert(e, p, file)
            self.assertTrue(q.static_reason.eq("unresolved").all())
            self.assertTrue(q[["endpoint", "static_exit", "static_net"]].isna().all().all())
            self.assertTrue(q.entry_gap.eq(end == 3).all())
        e, p, file = fixture(self.folder, {18: 5, 24: 2}, skip=(6, 9, 12, 15))
        q = convert(e, p, file)
        self.assertTrue(q.static_reason.eq("gap").all())
        self.assertTrue(q.static_trigger_s.isna().all())
        self.assertTrue(q.entry_s.eq(S + 18).all())
        self.assertEqual(q.static_exit_s.tolist(), [S + 24, S + 24, S + 30, S + 30])

    def test_wrong_window_wrong_mark_or_missing_side_refused(self):
        e, p, file = fixture(self.folder, {})
        for bad in [e.assign(s=S + 10), e.assign(d=2), e.assign(mark=BASE - 1), e.assign(r=11)]:
            with self.assertRaises(ValueError):
                convert(bad, p, file)
        for bad in [p.iloc[:3], p.assign(entry_s=S + 1), p.assign(side=1)]:
            with self.assertRaises(ValueError):
                convert(e, bad, file)
