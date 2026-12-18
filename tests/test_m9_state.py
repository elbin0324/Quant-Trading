"""Observable open-trade features at entry, a loss, a target and the delayed sale."""

from importlib.util import find_spec
from math import log1p
from types import SimpleNamespace
from unittest import TestCase, skipUnless

HAS_NUMPY = find_spec("numpy") is not None
if HAS_NUMPY:
    import numpy as np

    from quant.m9_state import features


def example(side=1, start=2000):
    offset = np.array([0, 0, 1, 1, 1, 0, 2, 2, 4.25, 3, 5, 2])
    t = start + np.arange(len(offset)) * 3
    p = 5000 + side * offset
    a = np.column_stack([t, p, p * 3, p * 0.4, 20 - side * offset / 8])
    row = SimpleNamespace(
        date="2025-01-02",
        s=start,
        trigger=start + 6,
        mark=5000,
        trigger_mark=5000 + side,
        price=5000,
        lo=4999.5,
        hi=5000.5,
        side=side,
        plan="break",
        cue=-side,
        level="prior_day_high",
        atr=1.0,
        z_pts=6.0,
        score=3.0,
    )
    return a, row


@skipUnless(HAS_NUMPY, "requires numpy")
class OpenState(TestCase):
    def test_future_prices_peers_and_order_outcomes_cannot_change_state(self):
        raw, row = example()
        for j in range(4, len(raw)):
            now = int(raw[j, 0])
            prefix = features(raw[: j + 1], row, 2012, now, 4)
            self.assertEqual(prefix, features(raw, row, 2012, now, 4))
            altered = raw.copy()
            altered[j + 1 :, 1:] = np.nan
            row.exit_s, row.gross, row.first_reason = -j, 1e9, "unresolved"
            self.assertEqual(prefix, features(altered, row, 2012, now, 4))
            self.assertTrue(all(type(v) is float and np.isfinite(v) for v in prefix.values()))
            self.assertTrue(all(k.startswith("st_") for k in prefix))
            self.assertEqual(len(prefix), 66)

    def test_runner_state_when_target_sale_fills_at_a_loss(self):
        raw, row = example()
        raw[9, 1] = 5000
        start, loss, touch, fill = [
            features(raw, row, 2012, t, 4) for t in (2012, 2015, 2024, 2027)
        ]
        self.assertEqual(tuple(start), tuple(fill))
        self.assertEqual((start["st_age"], start["st_profit"], start["st_pressure"]), (0, 0, 0))
        self.assertEqual((loss["st_profit"], loss["st_adverse"]), (-0.25, 0.25))
        self.assertEqual((loss["st_target_seen"], loss["st_overshoot"]), (0, 0))
        self.assertEqual((touch["st_target_seen"], touch["st_overshoot"]), (1, 0.25))
        self.assertEqual((touch["st_since_target"], touch["st_giveback"]), (0, 0))
        self.assertEqual((fill["st_target_seen"], fill["st_since_target"]), (1, -4.25))
        self.assertEqual((fill["st_profit"], fill["st_giveback"]), (-0.25, 4.25 / 4))

    def test_direction_uses_forecast_side_even_against_the_setup(self):
        states = []
        for side in (-1, 1):
            raw, row = example(side)
            q = features(raw, row, 2012, 2027, 4)
            self.assertEqual(q["st_side"], side)
            self.assertEqual((q["st_agreement"], q["st_break"], q["st_prior_level"]), (0, 1, 1))
            self.assertEqual((q["st_score"], q["st_entry_drift"]), (log1p(3), 0))
            self.assertEqual(
                (q["st_profit"], q["st_favorable"], q["st_adverse"]), (0.5, 3.25 / 4, 0.25)
            )
            self.assertEqual((q["st_giveback"], q["st_drawdown"]), (1.25 / 4, 1.25 / 4))
            self.assertEqual((q["st_profit_time"], q["st_clear_time"]), (0.6, 0.6))
            self.assertEqual(q["st_pressure"], 0)
            self.assertAlmostEqual(q["st_efficiency"], 2 / 6.5)
            self.assertAlmostEqual(q["st_flips"], 2 / 3)
            self.assertAlmostEqual(q["st_vix_easing"], 3 / 8)
            states.append(q)
        for name in states[0].keys() - {"st_side"}:
            self.assertAlmostEqual(states[0][name], states[1][name], msg=name)

    def test_time_weighting_and_tick_rounding(self):
        raw, row = example()
        row.z_pts = 6.25
        raw[5:, 0] = [2014, 2020, 2021, 2025, 2030, 2033, 2036]
        raw[8, 1] = 5004
        q = features(raw, row, 2012, 2030, 4)
        self.assertEqual(q["st_target_ratio"], 3.25 / 4)
        self.assertEqual(q["st_target_seen"], 0)
        self.assertAlmostEqual(q["st_profit_time"], 10 / 18)
        q = features(raw, row, 2012, 2033, 4)
        self.assertEqual((q["st_target_seen"], q["st_overshoot"]), (1, 0.75))

    def test_no_fill_forward_or_order_flow_inferred_from_peers(self):
        raw, row = example()
        raw[9, 2] *= 1.1
        raw[9, 3:] = np.nan
        state = features(raw, row, 2012, 2027, 4)
        for key in ("nq_known", "nq_gap", "rty_known", "rty_gap", "vix_known", "vix_easing"):
            self.assertEqual(state["st_" + key], 0)
        self.assertFalse(any("volume" in k for k in state))
        with self.assertRaises(ValueError):
            features(np.column_stack((raw, raw[:, 0])), row, 2012, 2027, 4)

    def test_lookbacks_stop_at_interruptions_and_measure_coverage(self):
        raw, row = example()
        old = raw[:2].copy()
        old[:, 0] -= 40
        old[:, 1:] += 8
        short = features(raw, row, 2012, 2027, 4)
        extended = features(np.vstack([old, raw]), row, 2012, 2027, 4)
        self.assertEqual(short, extended)
        self.assertEqual(short["st_coverage_30"], 27 / 30)
        self.assertEqual(short["st_coverage_300"], 27 / 300)
        self.assertEqual(short["st_pre_coverage"], 6 / 300)

    def test_cash_open_and_truncated_deadline_use_current_clock(self):
        raw, row = example(start=55785)
        self.assertEqual(features(raw, row, 55797, 55797, 4)["st_cash"], 0)
        self.assertEqual(features(raw, row, 55797, 55800, 4)["st_opening"], 1)
        raw, row = example(start=80895)
        q = features(raw, row, 80907, 80922, 4)
        self.assertEqual(q["st_minutes_left"], (82800 - 30 - 80922) / 60)

    def test_missing_clocks_and_broken_paths_are_rejected(self):
        raw, row = example()
        for entry, now, width in [
            (2012, 2026, 4),
            (2011, 2027, 4),
            (2012, 2006, 4),
            (2012, 2027, 0),
        ]:
            with self.assertRaises(ValueError):
                features(raw, row, entry, now, width)
        for bad in (np.delete(raw, np.s_[5:8], axis=0), raw.copy()):
            if len(bad) == len(raw):
                bad[8, 1] += 50
            with self.assertRaisesRegex(ValueError, "Interrupted"):
                features(bad, row, 2012, 2027, 4)
        flat = np.vstack([raw[:5], np.repeat(raw[4:5], 61, axis=0)])
        flat[5:, 0] = 2012 + 3 * np.arange(1, 62)
        with self.assertRaisesRegex(ValueError, "Interrupted"):
            features(flat, row, 2012, 2192, 4)
