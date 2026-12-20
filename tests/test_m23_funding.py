"""V23 response direction, ML veto, opposite control and exact funded cash."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(n) for n in ("numpy", "pandas"))
if HAS_RESEARCH:
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m21_reconcile import verify_rule
    from quant.m21_risk import risk
    from tests.test_m21_account import DAYS, tape


def trial(*, d=1, follow=True, predicted=4.00, mirror=False):
    side = d if follow else -d
    clock = 55869
    level = 20000 - side * 2
    e = pd.DataFrame(
        [
            dict(
                date=DAYS[0],
                s=clock,
                mark=20000,
                r=12,
                d=d,
                band=2,
                level_tick=level,
                high_tick=level if d > 0 else level + 16,
                low_tick=level if d < 0 else level - 16,
                atr_ticks=4.0,
                freeze_s=55800,
                kind="pre",
                sweep_s=55809,
                sweep_mark=level + d * 2,
                rule=side,
            )
        ]
    )
    raw = tape(side=side)
    raw[:, 0] += clock - 100
    p = paths(DAYS[0], raw, e, horizon=1800)
    s = pd.DataFrame(
        [
            dict(
                date=DAYS[0],
                s=clock,
                full_side=side,
                base_side=side if predicted > 3.72 + 1e-12 else 0,
                predicted_gross=predicted,
                n_long_trail=1,
                n_short_trail=1,
                z_long_trail=1,
                z_short_trail=1,
            )
        ]
    )
    inputs = s.assign(full_side=-s.full_side, base_side=0) if mirror else s
    outputs = replay(DAYS, e, p, inputs, lambda _: raw, deterministic=True)
    return DAYS, e, p, s, *outputs


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Decision(unittest.TestCase):
    def test_upper_lower_acceptance_failure_and_veto(self):
        for direction in (-1, 1):
            for acceptance in (False, True):
                for estimate in (3.72, 4.00):
                    args = trial(d=direction, follow=acceptance, predicted=estimate)
                    verify_rule(*args)
                    books = args[-1]["policies"]
                    self.assertEqual(books["full_dynamic"]["6"]["sent"], 1)
                    self.assertEqual(books["base_dynamic"]["6"]["sent"], int(estimate > 3.72))
                    self.assertTrue(
                        risk(args[4])["comparisons"]["full_runner120_vs_full_dynamic"]["6"][
                            "supported"
                        ]
                    )

    def test_reverse_book_preserves_unchanged_scores(self):
        args = trial(mirror=True)
        verify_rule(*args, mirror=True)
        self.assertEqual(args[3].full_side.iloc[0], 1)
        self.assertTrue(args[4].side.eq(-1).all())
        with self.assertRaises(ValueError):
            verify_rule(*args)

    def test_reject_invalid_clock_sweep_and_forecast(self):
        days, e, p, s, *result = trial()
        for field, value in (
            ("sweep_s", 55810),
            ("sweep_mark", 19999),
            ("mark", 19998),
            ("rule", -1),
            ("kind", "open"),
            ("r", 13),
            ("atr_ticks", 5.0),
            ("high_tick", 19999),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_rule(days, e.assign(**{field: value}), p, s, *result)
        for field, value in (("predicted_gross", 3.72), ("base_side", 0), ("full_side", -1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_rule(days, e, p, s.assign(**{field: value}), *result)
