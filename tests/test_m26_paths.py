"""Overnight clock and timed protective exits for V26."""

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

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m21_reconcile import verify
    from quant.m25_paths import convert

DAY, START, BASE = "2026-01-15", 27000, 24000


def case(folder, specials, start=START, side=1, end=7200, gap=()):
    moves = {t: (t // 3) % 2 for t in range(0, end + 1, 3) if t not in gap}
    moves.update(specials)
    dt = sorted(moves)
    change = [moves[i] for i in dt]
    raw = np.column_stack((start + np.array(dt), (BASE + np.array(change)) / 4))
    e = pd.DataFrame([dict(date=DAY, s=start, d=side, r=12, mark=BASE)])
    p = paths(DAY, raw, e.assign(d=1), horizon=7200)
    file = Path(folder) / "overnight.json.gz"
    with gzip.open(file, "wt") as f:
        json.dump([DAY, start, dt, change], f)
    return raw, e, p, file


@unittest.skipUnless(RESEARCH, "research extra")
class Overnight(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name

    def test_second_hour_profit_and_timed_ledger(self):
        raw, e, p, file = case(self.folder, {1800: 37, 3600: 40, 5400: 16, 7200: 50})
        q = convert(e, p, file, horizon=7200)
        self.assertTrue(p.loc[p.side == 1, "static_reason"].eq("target").all())
        self.assertTrue(q.endpoint_s.eq(34200).all())
        self.assertTrue(q.endpoint.eq(BASE + 50).all())
        self.assertTrue(q.loc[q.side == 1, "static_reason"].eq("time").all())
        sc = e[["date", "s"]].assign(
            base_side=0,
            full_side=1,
            n_long_trail=1,
            n_short_trail=1,
            z_long_trail=1,
            z_short_trail=1,
        )
        book = replay([DAY], e, q, sc, lambda _: raw, deterministic=True)
        verify([DAY], e, q, sc, *book, horizon=7200, deterministic=True)
        with self.assertRaises(ValueError):
            verify([DAY], e, q, sc, *book, horizon=1800, deterministic=True)

    def test_late_second_hour_stop_and_deadline_precedence(self):
        _, e, p, file = case(
            self.folder, {7191: -13, 7197: 8, 7199: -12, 7209: 25}, start=START + 9, end=7197
        )
        q = convert(e, p, file, horizon=7200)
        self.assertTrue(q.endpoint_s.eq(34218).all())
        long = q.loc[q.side == 1]
        self.assertEqual(long.static_reason.tolist(), ["stop", "time"])
        self.assertEqual(long.static_due_s.tolist(), [34206, 34209])
        self.assertEqual(long.static_exit_s.tolist(), [34206, 34218])
        self.assertEqual(long.static_net.tolist(), [8 * 125 - 372, 25 * 125 - 622])

    def test_interruption_censors_the_later_endpoint_even_if_one_side_exited(self):
        _, e, p, file = case(self.folder, {21: -20}, gap=range(4800, 4821, 3))
        q = convert(e, p, file, horizon=7200)
        self.assertTrue(q.endpoint_s.isna().all())
        self.assertTrue(q.loc[q.side == 1, "static_reason"].eq("stop").all())
        self.assertTrue(q.loc[q.side == -1, "static_reason"].eq("gap").all())
        _, e, p, file = case(self.folder, {}, end=3900)
        q = convert(e, p, file, horizon=7200)
        self.assertTrue(q.static_reason.eq("unresolved").all())
        self.assertTrue(q.static_net.isna().all())

    def test_only_overnight_decision_window_and_both_sides_on_zero_signal(self):
        for t in (START - 1, START + 10, 77380):
            with self.assertRaises(ValueError):
                case(self.folder, {}, start=t)
        _, e, p, file = case(self.folder, {}, side=0)
        self.assertEqual(len(convert(e, p, file, horizon=7200)), 4)
        with self.assertRaises(ValueError):
            convert(e, p, file)
        with self.assertRaises(ValueError):
            convert(e.assign(d=-1), p, file, horizon=7200)
