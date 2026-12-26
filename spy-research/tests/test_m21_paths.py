"""Adversarial, wholly synthetic tests for V21's observed-mark execution clock."""

import unittest
from importlib.util import find_spec
from math import ceil
from random import Random

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_paths import ARMS, COLUMNS, DELAYS, KEY, MANAGEMENT, paths

DAY, S, BASE = "2026-01-15", 1000, 24000


def reaction(observations, d=1, r=12, day=DAY, s=S, **options):
    raw = np.array([[s + i, (BASE + d * v) / 4] for i, v in sorted(observations.items())])
    events = pd.DataFrame([dict(date=day, s=s, d=d, mark=BASE, r=r)])
    return paths(day, raw, events, **options).set_index(["side", "delay"])


def stream(v, horizon, lag, side, risk, arm):
    """Independent order-by-order reference for continuous paths."""
    due, reason, trigger = horizon, "time", None
    fill = peak = None
    for t, mark in v.items():
        if t < lag:
            continue
        if fill is None:
            fill = mark
        gain = side * (mark - fill)
        if t >= due:
            return trigger, due, t, reason, gain * 125
        if trigger is not None:
            continue
        if arm == "trail" and gain >= risk and (peak is not None or t + lag < horizon):
            peak = gain if peak is None else max(peak, gain)
        if peak is not None and gain <= peak - ceil(0.75 * risk):
            signal = "trail"
        elif gain <= -risk:
            signal = "stop"
        elif gain >= risk * (1 if arm == "early" else 3 if peak is not None else 2):
            signal = "target"
        else:
            continue
        trigger = t
        if t + lag < horizon:
            due, reason = t + lag, signal
    raise AssertionError("Expected full coverage")


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def test_event_loop_parity_on_irregular_synthetic_paths(self):
        rng = Random(219)
        for horizon in (600, 1800):
            for _ in range(16):
                t, move, risk = 0, 0, rng.randint(12, 45)
                v = {0: 0}
                while t < horizon:
                    t += rng.randint(1, 10)
                    move += rng.choice((-7, -2, -1, 1, 2, 7))
                    v[t] = move
                panel = reaction(v, r=risk, horizon=horizon)
                for (side, lag), row in panel.iterrows():
                    for arm in ARMS:
                        at, due, end, reason, gross = stream(v, horizon, lag, side, risk, arm)
                        signal = row[arm + "_trigger_s"]
                        self.assertEqual(None if pd.isna(signal) else signal - S, at)
                        self.assertEqual(row[arm + "_due_s"], S + due)
                        self.assertEqual(row[arm + "_exit_s"], S + end)
                        self.assertEqual(row[arm + "_reason"], reason)
                        self.assertEqual(row[arm + "_gross"], gross)

    def test_explicit_ten_minutes_and_shared_thirty_minute_prefix(self):
        for v in [
            {0: 0, 1: 1, 20: 10, 23: 8, 26: 7, 32: 5},
            {0: 0, 6: 0, 12: 2, 14: 40, 20: 30, 26: 1},
            {i: i % 2 for i in range(1802)},
        ]:
            default = reaction(v)
            pd.testing.assert_frame_equal(default, reaction(v, horizon=600))
            extended = reaction(v, horizon=1800)
            if len(v) < 100:
                pd.testing.assert_frame_equal(default, extended)
            else:
                for a in ARMS:
                    self.assertTrue(default[a + "_exit_s"].eq(S + 600).all())
                    self.assertTrue(extended[a + "_exit_s"].eq(S + 1800).all())

    def test_delayed_reaction_after_short_horizon_and_extended_tie(self):
        v = {i: i % 2 for i in range(1801)}
        for at in (594, 815, 1794):
            source = v | {at: 24, at + 1: 36}
            short = reaction(source).loc[1, 6]
            self.assertTrue(pd.isna(short.touch_s))
            self.assertEqual(short.static_exit_s, S + 600)
            extended = reaction(source, horizon=1800).loc[1, 6]
            self.assertEqual(extended.static_trigger_s, S + at)
            self.assertEqual(extended.static_exit_s, S + at + 6)
            if at == 1794:
                self.assertEqual(extended.static_reason, "time")
                self.assertTrue(pd.isna(extended.touch_s))
            else:
                self.assertEqual(extended.touch_s, S + at)
                self.assertEqual(extended.trail_exit_s, S + at + 7)
                prefix = reaction(dict(list(source.items())[: at + 1]), horizon=1800).loc[1, 6]
                pd.testing.assert_series_equal(prefix[MANAGEMENT], extended[MANAGEMENT])
                self.assertEqual(prefix.trail_reason, "unresolved")

    def test_thirty_minute_runway_and_late_gap(self):
        old = "2021-06-25"
        flat = {i: i % 2 for i in range(730)}
        before_pause = reaction(flat | {2800: 2}, day=old, s=78255, horizon=1800)
        self.assertTrue(before_pause.static_exit_s.isna().all())
        self.assertTrue(before_pause.static_reason.eq("unresolved").all())
        for day, s in [(old, 78256), (old, 81000), (DAY, 80956)]:
            with self.assertRaises(ValueError):
                reaction(flat, day=day, s=s, horizon=1800)
        late = reaction(flat | {790: 24, 796: -40, 802: 3}, horizon=1800)
        self.assertTrue(late.static_reason.eq("gap").all())
        self.assertTrue(late.touch_s.isna().all())
        for lag in DELAYS:
            self.assertEqual(late.loc[1, lag].static_exit_s, S + 790 + lag)
        for invalid in (True, 900, 1800.0, -600):
            with self.assertRaises(ValueError):
                reaction(flat, horizon=invalid)
        with self.assertRaises(ValueError):
            reaction(flat | {0: 1}, horizon=1800)

    def test_committed_orders_survive_reversal_both_sides_and_delays(self):
        for d in (-1, 1):
            for lag, cost in ((6, 372), (12, 622)):
                v = {
                    0: 0,
                    6: 1,
                    lag: 2,
                    lag + 3: 16,
                    lag + 5: 22,
                    lag + 6: 13,
                    lag + 7: -10,
                    2 * lag + 3: -9,
                    2 * lag + 6: 30,
                    2 * lag + 7: 35,
                }
                row = reaction(v, d).loc[d, lag]
                self.assertEqual(row.entry, BASE + d * 2)
                self.assertEqual(row.touch_s, S + lag + 3)
                self.assertAlmostEqual(row.m_fill_slip, 2 / 12)
                self.assertEqual(row.trail_floor, 11)
                for arm, trigger, finish, reason in [
                    ("early", 3, -11, "target"),
                    ("trail", 6, 28, "trail"),
                    ("static", 7, 33, "stop"),
                ]:
                    self.assertEqual(row[arm + "_trigger_s"], S + lag + trigger)
                    self.assertEqual(row[arm + "_due_s"], S + 2 * lag + trigger)
                    self.assertEqual(row[arm + "_exit_s"], S + 2 * lag + trigger)
                    self.assertEqual(row[arm + "_reason"], reason)
                    self.assertFalse(row[arm + "_gap"])
                    self.assertEqual(row[arm + "_gross"], 125 * finish)
                    self.assertEqual(row[arm + "_net"], 125 * finish - cost)

    def test_direct_jump_and_rounded_monotone_floor(self):
        for first, trigger, reason in [(26, 14, "trail"), (40, 9, "target")]:
            row = reaction({0: 0, 6: 0, 9: first, 10: 33, 12: 24, 14: 23, 15: 5, 20: 4}, r=13).loc[
                1, 6
            ]
            self.assertEqual(row.touch_s, S + 9)
            self.assertEqual(row.static_trigger_s, S + 9)
            self.assertEqual(row.early_trigger_s, S + 9)
            self.assertEqual(row.trail_trigger_s, S + trigger)
            self.assertEqual(row.trail_reason, reason)
            self.assertEqual(row.trail_floor, max(first, 33) - 10)
            self.assertEqual(row.trail_exit_s, S + trigger + 6)

    def test_actual_prints_define_risk_and_action(self):
        # The +30 tick pre-entry jump and prices at nominal times cannot be used.
        row = reaction({0: 0, 5: 30, 11: 1, 14: 3, 17: -9, 21: 18, 26: 2, 32: -8}).loc[1, 12]
        self.assertEqual(row.entry_s, S + 14)
        self.assertEqual(row.entry, BASE + 3)
        self.assertTrue(pd.isna(row.touch_s))
        self.assertTrue(row[MANAGEMENT].isna().all())
        for a in ARMS:
            self.assertEqual(row[a + "_reason"], "stop")
            self.assertEqual(row[a + "_trigger_s"], S + 17)
            self.assertEqual(row[a + "_due_s"], S + 29)
            self.assertEqual(row[a + "_exit_s"], S + 32)
            self.assertEqual(row[a + "_net"], -11 * 125 - 622)

    def test_manager_observes_one_prefix_even_if_the_exit_is_unknown(self):
        v = {0: 0, 6: 0, 10: -3, 15: 4, 16: 10, 25: 9, 34: 8, 41: 7, 45: 15}
        row = reaction(v).loc[1, 6]
        self.assertEqual(row.touch_s, S + 45)
        self.assertEqual(row.m_elapsed, 39)
        self.assertEqual(row.m_fill_lag, 6)
        self.assertEqual(row.m_count, 8)
        self.assertEqual(row.m_gain, 15 / 12)
        self.assertEqual(row.m_adverse, 3 / 12)
        self.assertEqual(row.m_efficiency, 15 / 27)
        self.assertEqual(row.m_recent, 11 / 12)
        self.assertEqual(row.early_reason, "unresolved")
        self.assertEqual(row.early_trigger_s, S + 45)
        for future in (-20, 40):
            filled = reaction(v | {46: future, 51: future, 52: 2}).loc[1, 6]
            self.assertEqual(filled.early_reason, "target")
            self.assertEqual(filled.early_exit_s, S + 51)
            self.assertEqual(filled.early_gross, 125 * future)
            keys = ["touch_s", *MANAGEMENT]
            pd.testing.assert_series_equal(filled[keys], row[keys])

    def test_prequeued_deadline_wins_ties_and_never_triggers_a_barrier(self):
        v = {i: i % 2 for i in range(601)}
        for at in (593, 594, 600):
            row = reaction(v | {at: 24}).loc[1, 6]
            self.assertEqual(row.static_due_s, S + (599 if at == 593 else 600))
            self.assertEqual(row.static_reason, "target" if at == 593 else "time")
            self.assertEqual(pd.isna(row.touch_s), at >= 594)
            self.assertEqual(pd.isna(row.static_trigger_s), at >= 600)
            self.assertEqual(row.trail_exit_s, S + 600)
        v.pop(599)
        row = reaction(v | {593: 24}).loc[1, 6]
        self.assertEqual(row.static_reason, "target")
        self.assertEqual(row.static_due_s, S + 599)
        self.assertEqual(row.static_exit_s, S + 600)

    def test_prearrival_gap_does_not_cancel(self):
        frame = reaction({0: 0, 1: 1, 20: 10, 22: 12, 26: 8, 32: -4})
        for lag in DELAYS:
            row = frame.loc[1, lag]
            self.assertTrue(row.entry_gap)
            self.assertEqual(row.entry_s, S + 20)
            self.assertEqual(row.entry, BASE + 10)
            self.assertTrue(pd.isna(row.touch_s))
            for a in ARMS:
                self.assertTrue(row[a + "_gap"])
                self.assertEqual(row[a + "_gap_s"], S + 20)
                self.assertEqual(row[a + "_reason"], "gap")
                self.assertEqual(row[a + "_exit_s"], S + 20 + lag)
        missing = reaction({0: 0, 1: 1, 600: 10, 610: 8})
        self.assertTrue(missing.entry.isna().all())
        self.assertTrue(missing.entry_gap.all())
        for a in ARMS:
            self.assertTrue(missing[a + "_net"].isna().all())
            self.assertTrue(missing[a + "_reason"].eq("unresolved").all())

    def test_gap_preserves_pending_or_sends_new_delayed_order(self):
        row = reaction({0: 0, 6: 0, 8: 12, 10: -20, 11: -21, 25: 30}).loc[1, 6]
        for a, at in (("early", 8), ("static", 10), ("trail", 10)):
            self.assertEqual(row[a + "_trigger_s"], S + at)
            self.assertEqual(row[a + "_due_s"], S + at + 6)
            self.assertEqual(row[a + "_exit_s"], S + 25)
            self.assertEqual(row[a + "_gap_s"], S + 25)
            self.assertEqual(row[a + "_reason"], "gap")
        for when, v in [(24, 3), (10, 130)]:
            row = reaction({0: 0, 6: 0, 8: 1, when: v, when + 5: -40, when + 6: -50}).loc[1, 6]
            self.assertFalse(row.entry_gap)
            self.assertTrue(pd.isna(row.touch_s))
            self.assertTrue(pd.isna(row.static_trigger_s))
            self.assertEqual(row.static_gap_s, S + when)
            self.assertEqual(row.static_exit_s, S + when + 6)
            self.assertEqual(row.static_gross, -50 * 125)

    def test_stale_carry_through_emergency_exit_and_unpriced_recovery(self):
        for gap in (False, True):
            v = {i: 0 for i in range(190) if not gap or not 161 <= i <= 174}
            row = reaction(v).loc[1, 6]
            self.assertEqual(row.static_gap_s, S + (175 if gap else 180))
            self.assertEqual(row.static_reason, "unresolved")
            self.assertTrue(pd.isna(row.static_net))
            priced = reaction(v | {190: 1}).loc[1, 6]
            self.assertEqual(priced.static_exit_s, S + 190)
            self.assertEqual(priced.static_gross, 125)
            self.assertEqual(priced.static_reason, "gap")

    def test_scheduled_pause_is_never_a_recovery(self):
        frame = reaction({0: 0, 6: 0, 12: 3, 1600: 1}, day="2021-06-25", s=79400)
        self.assertFalse(frame.entry_gap.any())
        self.assertTrue(frame.static_exit_s.isna().all())
        self.assertTrue(frame.static_gap.all())

    def test_unique_paths_and_invalid_inputs(self):
        raw = np.array([[S, BASE / 4], [S + 6, BASE / 4 + 1]])
        events = pd.DataFrame([dict(date=DAY, s=S, d=1, r=12, mark=BASE)])
        self.assertEqual(paths(DAY, raw, events.iloc[:0]).columns.tolist(), COLUMNS)
        frame = paths(DAY, raw, events)
        self.assertEqual(len(frame), 4)
        self.assertFalse(frame.duplicated(KEY).any())
        for patch in (
            dict(date=None),
            dict(s=S + 1),
            dict(d=0),
            dict(mark=BASE + 1),
            dict(r=11),
            dict(r=12.5),
            dict(d=True),
        ):
            with self.assertRaises(ValueError):
                paths(DAY, raw, events.assign(**patch))
        with self.assertRaises(ValueError):
            paths(DAY, raw, pd.concat([events, events]))
        for source in (raw[::-1], raw + [0, 0.125], raw + [0.5, 0]):
            with self.assertRaises(ValueError):
                paths(DAY, source, events)
