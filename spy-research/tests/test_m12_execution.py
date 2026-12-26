"""Check the common clock, disruption handling and three-leg protection."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m9_three import combine
    from quant.m12_execution import COLUMNS, distance, leg, paths, three_legs
    from tools.m12_path_check import stream

OLD, NEW = "2021-06-25", "2021-06-28"
S, P = 55800, 5000.0


def tape(seconds, moves, s=S):
    return np.column_stack((s + np.asarray(seconds), P + np.asarray(moves)))


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def test_distance_and_invalid_inputs(self):
        for atr, pts in [(0.1, 3), (1.5, 3), (1.5001, 3.25), (4.125, 8.25), (11, 20)]:
            self.assertEqual(distance(atr), pts)
        for atr in [0, -1, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                distance(atr)
        raw = tape([0, 6], [0, 0])
        for patch in [
            dict(trigger=S + 1),
            dict(side=0),
            dict(delay=3),
            dict(pts=3.01),
            dict(target_pts=0),
            dict(raw=tape([0, 0], [0, 1])),
        ]:
            args = dict(day=NEW, raw=raw, s=S, trigger=S, pts=3, side=1)
            with self.assertRaises(ValueError):
                leg(**(args | patch))
        events = pd.DataFrame([dict(s=S, trigger=S, atr=1, mark=P + 1)])
        with self.assertRaises(ValueError):
            paths(NEW, raw, events)
        self.assertEqual(list(paths(NEW, raw, events.iloc[:0])), COLUMNS)

    def test_irregular_deadline_shared_between_decisions(self):
        at = np.r_[np.arange(0, 600, 3), 604, 609]
        q = np.arange(len(at)) % 3 * 0.25
        q[-2:] = [1, -12]
        raw = tape(at, q)
        events = pd.DataFrame(
            [dict(s=S, trigger=S + t, atr=1.125, mark=P + q[i]) for i, t in [(0, 0), (40, 120)]],
            index=[8, 3],
        )
        r = paths(NEW, raw, events)
        pd.testing.assert_frame_equal(r, paths(NEW, raw[:-1], events))
        self.assertTrue(r.index.equals(events.index))
        for prefix, delay in (("n", 6), ("z", 12)):
            self.assertEqual(list(r[prefix + "_entry_s"]), [S + delay, S + 120 + delay])
            for key in ("long", "short", "fixed"):
                self.assertEqual(list(r[prefix + "_" + key + "_exit_s"]), [S + 604] * 2)
                self.assertEqual(list(r[prefix + "_" + key + "_reason"]), ["time"] * 2)
            self.assertTrue((r[prefix + "_long_gross"] == -r[prefix + "_short_gross"]).all())

    def test_stop_ties_deadline_and_pending_reversals(self):
        for delay in (6, 12):
            for at, reason in ((600 - delay // 2, "stop"), (599, "time"), (600, "time")):
                q = np.arange(601) % 2 * 0.25
                q[at] = -3
                raw = tape(np.arange(601), q)
                r = leg(NEW, raw, S, S, 3, 1, delay)
                self.assertEqual((r["reason"], r["exit_s"]), (reason, S + 600))
                self.assertEqual(r["stop_s"], S + at if at < 600 else None)
                self.assertEqual(r["gross"], -15 if at == 600 else 0)
        raw = tape([0, 6, 8, 9, 11, 13], [0, 0, -3, 6, 5, -8])
        r = leg(NEW, raw, S, S, 3, 1, target_pts=3)
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("stop", S + 11, 25))
        self.assertEqual((r["low"], r["high"], r["intra_drawdown"]), (-15, 30, 15))

    def test_interruptions_override_pending_orders(self):
        raw = tape([0, 10, 21], [0, 25, 24])
        r = paths(NEW, raw, pd.DataFrame([dict(s=S, trigger=S, atr=1, mark=P)])).iloc[0]
        self.assertEqual((r.n_long_reason, r.n_long_net, r.n_short_net), ("gap", -8.72, 1.28))
        self.assertEqual((r.z_long_reason, r.z_long_exit_s, r.z_long_net), ("cancel", S + 21, 0))
        self.assertTrue(pd.isna(r.z_entry_s))
        raw = tape([0, 6, 9, 12], [0, 0, -3, 23])
        r = leg(NEW, raw, S, S, 3, 1)
        self.assertEqual((r["reason"], r["stop_s"], r["gross"]), ("gap", S + 9, 115))

    def test_frozen_run_includes_history_and_waits_for_changed_mark(self):
        at = np.arange(-174, 609, 3)
        q = np.zeros(len(at))
        q[-1] = 1
        r = leg(NEW, tape(at, q), S, S, 3, 1)
        self.assertEqual((r["reason"], r["exit_s"], r["net"]), ("cancel", S + 606, 0))
        q[at == 6] = 0.25
        r = leg(NEW, tape(at[58:], q[58:]), S, S, 3, 1)
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("gap", S + 606, 3.75))
        r = leg(NEW, tape(at[58:-1], q[58:-1]), S, S, 3, 1)
        self.assertEqual((r["reason"], r["exit_s"], r["net"]), ("unresolved", 82800, None))

    def test_pause_and_session_close_are_hard_limits(self):
        for day, limit in [(OLD, 80100), (NEW, 82800)]:
            s = limit - 645
            raw = tape([0, 6, 9, 645, 1545], [0, 0, -3, 1, 2], s)
            r = leg(day, raw, s, s, 3, 1)
            self.assertEqual((r["reason"], r["exit_s"], r["stop_s"]), ("unresolved", limit, s + 9))
            self.assertIsNone(r["gross"])
            with self.assertRaises(ValueError):
                leg(day, raw, s + 6, s + 6, 3, 1)
        self.assertEqual(leg(OLD, tape([0], [0], 81000), 81000, 81000, 3, 1)["exit_s"], 82800)

    def test_all_path_fields_match_independent_stream(self):
        rng = np.random.default_rng(12026)
        reasons = set()
        for i in range(100):
            at = np.cumsum(rng.integers(1, 11, 160))
            at -= at[4]
            j = 4 if i % 2 else 12
            q = rng.integers(-4, 5, size=len(at)) * 0.25
            if i % 3:
                q = q.cumsum()
            if i % 5 == 0:
                at[rng.integers(j + 1, j + 40) :] += 11
            if i % 7 == 0:
                q[rng.integers(j + 1, j + 30) :] += 50
            if i % 11 == 0:
                q[j + 3 : j + 100] = q[j + 2]
            if i % 13 == 0:
                at = at[: j + 1 + i % 8]
                q = q[: len(at)]
            raw = tape(at, q)
            trigger = S + int(at[j])
            pts = rng.integers(12, 32) * 0.25
            events = pd.DataFrame([dict(s=S, trigger=trigger, mark=P + q[j], atr=pts / 2)])
            actual = paths(NEW, raw, events).iloc[0]
            for prefix, delay in (("n_", 6), ("z_", 12)):
                for label, side, width in [
                    ("long_", 1, pts),
                    ("short_", -1, pts),
                    ("fixed_", 1, None),
                ]:
                    expected = stream(raw, S, trigger, width, side, delay)
                    reasons.add(expected["reason"])
                    for field, value in expected.items():
                        suffix = field if field in ("entry", "entry_s") else label + field
                        key = prefix + suffix
                        if key not in actual:
                            continue
                        self.assertEqual(
                            None if pd.isna(actual[key]) else actual[key], value, (i, key)
                        )
                    if width:
                        target = 2.5
                        self.assertEqual(
                            leg(NEW, raw, S, trigger, width, side, delay, target),
                            stream(raw, S, trigger, width, side, delay, target),
                        )
        self.assertEqual(reasons, {"time", "stop", "gap", "cancel", "unresolved"})


@unittest.skipUnless(RESEARCH, "research extra")
class ThreeContracts(unittest.TestCase):
    def test_ratchets_match_separate_irregular_scalar_paths(self):
        rng = np.random.default_rng(12012)
        activations = 0
        for i in range(120):
            at = np.cumsum(rng.integers(1, 7, 230))
            at -= at[0]
            if i % 9 == 0:
                at[6:] += 15
            q = np.cumsum(rng.integers(-9, 10, len(at))) / 4
            raw = tape(at, q)
            side, delay = (1 if i % 2 else -1), (6 if i % 4 < 2 else 12)
            pts = int(rng.integers(12, 41)) / 4
            half = np.ceil(2 * pts) / 4
            row = SimpleNamespace(date=NEW, s=S, trigger=S, pts=pts, mark=P + q[0], side=side)
            args = raw, S, S, pts, side, delay
            first = stream(*args, half)
            locks = []
            if first["reason"] == "target":
                locks.append((first["exit_s"], 0.75 if delay == 6 else 1.25))
            second = stream(*args, pts, locks=locks)
            if second["reason"] == "target":
                locks.append((second["exit_s"], half))
            activations += len(locks)
            runner = stream(*args, locks=locks)
            actual = three_legs(*raw.T, row, delay)
            self.assertEqual(actual["ratchet"], (first, second, runner))
            self.assertEqual(actual["ladder"], (first, stream(*args, pts), stream(*args)))
        self.assertGreater(activations, 40)

    def test_fee_cover_arms_at_fill_and_mirrors_short(self):
        for sign in (1, -1):
            t, p = tape(
                [0, 6, 9, 10, 12, 15, 18, 21], sign * np.array([0, 0, 2, 0.5, 0.75, 0.25, -3, -4])
            ).T
            row = SimpleNamespace(date=NEW, s=S, trigger=S, pts=3, mark=P, side=sign)
            choices = three_legs(t, p, row, 6)
            self.assertEqual([a["exit_s"] - S for a in choices["base"]], [21, 21, 21])
            self.assertEqual([a["exit_s"] - S for a in choices["ladder"]], [12, 21, 21])
            a, b, c = choices["ratchet"]
            self.assertEqual((a["target_s"], b["stop_s"], c["stop_s"]), (S + 9, S + 12, S + 12))
            result = combine(t, p, row, choices["ratchet"], 372)
            self.assertEqual(
                (result["net"], result["high"], result["intra_drawdown"]), (-4.91, 30, 23.75)
            )

    def test_same_mark_target_fills_and_stress_tick_rounding(self):
        row = SimpleNamespace(date=NEW, s=S, trigger=S, pts=3.25, mark=P, side=1)
        t, p = tape([0, 6, 12, 18, 24, 30], [0, 0, 0, 3.25, 1.75, 1]).T
        a, b, c = three_legs(t, p, row, 12)["ratchet"]
        self.assertEqual((a["target_pts"], b["target_pts"]), (1.75, 3.25))
        self.assertEqual(
            (a["exit_s"], b["exit_s"], c["stop_s"], c["exit_s"]), (S + 24, S + 24, S + 24, S + 30)
        )
        p[3:5] = [P + 1.75, P + 1.25]
        a, b, c = three_legs(t, p, row, 12)["ratchet"]
        self.assertEqual((a["exit_s"], b["stop_s"], c["stop_s"]), (S + 24, S + 24, S + 24))

    def test_pending_second_target_remains_binding(self):
        row = SimpleNamespace(date=NEW, s=S, trigger=S, pts=3, mark=P, side=1)
        t, p = tape([0, 6, 9, 10, 12, 13, 15], [0, 0, 1.5, 3, 0, -1, -2]).T
        a, b, c = three_legs(t, p, row, 6)["ratchet"]
        self.assertEqual(
            (a["exit_s"], b["target_s"], b["reason"], b["exit_s"]),
            (S + 12, S + 10, "target", S + 13),
        )
        self.assertEqual((c["stop_s"], c["exit_s"]), (S + 12, S + 15))


if __name__ == "__main__":
    unittest.main()
