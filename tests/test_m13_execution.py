"""Verify Model 13 paths with an independent observation-by-observation replay."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m12_execution import COLUMNS as CORE
    from quant.m13_execution import COLUMNS, distance, paths
    from tools.m13_path_check import stream

DAY = "2025-01-08"
S = 55800
P = 5000


def run_path(times, moves, s=S, day=DAY, atr=1):
    raw = np.column_stack((s + np.array(times), P + np.array(moves)))
    event = pd.DataFrame([dict(trigger=s, mark=P, current_atr=atr, date=day)], index=[42])
    return paths(day, raw, event).loc[42]


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def test_decision_time_range_and_identity(self):
        for atr, pts in [(0.1, 8), (1.0001, 8.25), (1.5, 12), (2.5, 20), (8, 20)]:
            self.assertEqual(distance(atr), pts)
        for invalid in [0, -1, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                distance(invalid)
        for times, moves in [([1], [0]), ([0], [0.25]), ([0, 0], [0, 1]), ([0, 1], [0, 0.1])]:
            with self.assertRaises(ValueError):
                run_path(times, moves)
        self.assertEqual(COLUMNS[: len(CORE)], CORE)
        self.assertEqual(list(paths(DAY, None, pd.DataFrame())), COLUMNS)

    def test_shared_deadline_and_independence_of_earlier_exit(self):
        t = np.arange(0, 7206, 3)
        q = (t % 2) * 0.25
        q[t == 600], q[t == 7200] = 2, 7
        r = run_path(t, q)
        self.assertEqual((r.n_entry_s, r.z_entry_s), (S + 6, S + 12))
        self.assertEqual((r.n_long_exit_s, r.z_long_exit_s), (S + 7200,) * 2)
        self.assertEqual((r.n_long_gross, r.z_short_gross), (35, -35))
        self.assertEqual((r.n_long_quick_exit_s, r.z_long_quick_gross), (S + 600, 10))
        q[t >= 603] += 50
        g = run_path(t, q)
        pd.testing.assert_series_equal(r.filter(like="_quick_"), g.filter(like="_quick_"))
        self.assertEqual(g.n_long_reason, "gap")

    def test_clipped_at_old_pause_or_modern_close(self):
        for day, limit in [("2021-06-25", 80100), ("2021-06-28", 82800)]:
            t = np.arange(0, 1900, 3)
            s = limit - 1845
            r = run_path(t, t % 2, s=s, day=day)
            self.assertEqual((r.n_fixed_exit_s, r.z_long_exit_s), (limit - 30,) * 2)
            with self.assertRaises(ValueError):
                run_path(t, t % 2, s=s + 1, day=day)
            r = run_path([0, 6, 9, 1845, 2745], [0, 0, 1, 2, 3], s=s, day=day)
            self.assertEqual((r.n_long_reason, r.n_long_exit_s), ("unresolved", limit))
            self.assertTrue(pd.isna(r.n_long_gross))

    def test_trigger_equality_and_earlier_pending_order(self):
        for delay, key in [(6, "n"), (12, "z")]:
            for hit, reason in [(7200 - delay // 2, "stop"), (7199, "time"), (7200, "time")]:
                t = np.arange(7201)
                q = (t % 2) * 0.25
                q[hit] = -8
                r = run_path(t, q)
                self.assertEqual(r[f"{key}_long_reason"], reason)
                self.assertEqual(r[f"{key}_long_exit_s"], S + 7200)
        t = [0, 6, 9, 12, 15, 18, 21]
        for sign, label in [(1, "long"), (-1, "short")]:
            q = np.array([0, 0, 8, 13, 5, -9, 10]) * sign
            r = run_path(t, q)
            self.assertEqual(r[f"n_{label}_target_gross"], 65)
            self.assertEqual(r[f"n_{label}_trail_reason"], "trail")
            self.assertEqual(r[f"n_{label}_trail_gross"], -45)
            self.assertEqual(r[f"n_{label}_gross"], 50)
            q = np.array([0, 0, -8, 10, -10, 1, 2]) * sign
            r = run_path(t, q)
            self.assertEqual(r[f"n_{label}_trail_reason"], "stop")
            self.assertEqual(r[f"n_{label}_target_gross"], 50)

    def test_gap_overrides_orders_and_stale_run_includes_predecision_marks(self):
        r = run_path([0, 6, 9, 20], [0, 0, 8, 2])
        self.assertEqual((r.n_long_target_reason, r.z_long_reason), ("gap", "cancel"))
        self.assertEqual((r.n_long_target_net, r.z_long_net), (6.28, 0))
        t = np.arange(-174, 7300, 3)
        q = np.zeros(len(t))
        q[-1] = 1
        r = run_path(t, q)
        self.assertEqual((r.n_long_reason, r.n_long_exit_s), ("cancel", S + t[-1]))
        q[t == 3] = 0.25
        r = run_path(t, q)
        self.assertEqual((r.n_long_quick_reason, r.n_long_quick_exit_s), ("gap", S + t[-1]))

    def test_every_column_against_independent_scalar_replay(self):
        rng = np.random.default_rng(13026)
        reasons = set()
        for i in range(100):
            start = 4
            times = np.cumsum(rng.integers(1, 11, 1600))
            times += (80500 if i % 2 else S) - times[start]
            steps = rng.integers(-6, 7, len(times)) / 4
            moves = steps.cumsum() if i % 3 else steps
            if i % 5 == 0:
                times[rng.integers(start + 1, start + 100) :] += 11
            if i % 7 == 0:
                moves[rng.integers(start + 1, start + 100) :] += 35
            if i % 11 == 0:
                moves[start + 3 : start + 120] = moves[start + 2]
            length = start + i % 8 + 1 if i % 13 == 0 else len(times)
            tape = np.c_[times, P + moves][:length]
            risk = int(rng.integers(32, 81)) / 4
            event = pd.DataFrame(
                [dict(trigger=times[start], mark=tape[start, 1], current_atr=risk / 8)]
            )
            r = paths(DAY, tape, event).iloc[0]
            tape = tape.tolist()
            expected = {"pts": risk}
            for key, delay in [("n", 6), ("z", 12)]:
                for name, sign in [("long", 1), ("short", -1)]:
                    for rule in ("base", "quick", "target", "trail", "fixed"):
                        label = name if rule == "base" else f"{name}_{rule}"
                        if rule == "fixed":
                            if sign == -1:
                                continue
                            label = "fixed"
                        pos = stream(tape, start, sign, risk, delay, rule)
                        reasons.add(pos["reason"])
                        for field, value in pos.items():
                            suffix = field if field in ("entry", "entry_s") else f"{label}_{field}"
                            column = f"{key}_{suffix}"
                            if column in r:
                                expected[column] = value
            self.assertEqual(set(expected), set(r.index))
            for column, value in expected.items():
                actual = None if pd.isna(r[column]) else r[column]
                self.assertEqual(actual, value, (i, column))
        self.assertEqual(
            reasons, {"trail", "target", "stop", "gap", "time", "cancel", "unresolved"}
        )
