"""Decision handoffs, per-leg units and account evidence."""

from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import patch

from tools.m9_report import trade

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_dynamic as dyn
    from tools import m9_integrated as joint
    from tools import m9_ladder as ladder


@skipUnless(RESEARCH, "research dependencies")
class Sequence(TestCase):
    def test_trigger_is_not_the_delayed_sale(self):
        t = np.array([0, 3, 6])
        for side in (-1, 1):
            p = 5000 + side * np.array([0, 3, -1])
            a = dict(target=5000 + 3 * side, barrier_s=3, exit_s=6, reason="gap")
            self.assertEqual(dyn.first_touch(t, p, side, a), 3)
            a["barrier_s"] = 6
            self.assertIsNone(dyn.first_touch(t, p, side, a))
            a["barrier_s"] = None
            self.assertIsNone(dyn.first_touch(t, p, side, a))

    def test_three_decisions_use_prior_continuation_labels(self):
        # Two paid legs account for 30. Every complete alternative pays three fees.
        def payoff(profit):
            return dict(gross=profit, cost=11.16, last_net=profit - 30 - 3.72)

        paths = {
            k: payoff(30 + i * 3)
            for i, k in enumerate(
                [
                    "ladder",
                    "lock",
                    "close",
                    "follow",
                    "runners",
                    "one",
                    "first",
                    "cut1",
                    "cut2",
                    "cut3",
                ]
            )
        }
        r = dict(
            scenario="normal",
            date="2023-01-04",
            idx=1,
            fill=dict(x=1),
            early=dict(x=1),
            touch=dict(x=1),
            paths=paths,
            early_s=10,
            touch_s=20,
            runner_barrier_s=None,
        )
        self.assertAlmostEqual(ladder.labels(r, "fill")["trail"], 9)

        def predict(x, y, d):
            return pd.DataFrame({"choice": ["trail"]})

        with patch.object(ladder.m9_adapt, "fit_predict", predict):
            ladder.train([r], "fill")
            self.assertEqual(ladder.labels(r, "touch")["trail"], 13)
            ladder.train([r], "touch")
            self.assertEqual(ladder.labels(r, "early")["hold"], 13)
            ladder.train([r], "early")
        filled = ladder.execution(r, "dynamic")
        self.assertEqual(filled["gross"], 54)
        self.assertIsNone(filled["touch_choice"])
        self.assertIsNone(filled["fill_choice"])
        self.assertEqual(ladder.execution(r, "managed")["gross"], 39)

    def test_stress_labels_never_present(self):
        for step in ("early", "touch", "fill"):
            self.assertTrue(
                all(np.isnan(v) for v in ladder.labels(dict(scenario="both"), step).values())
            )
            self.assertTrue(
                all(np.isnan(v) for v in dyn.targets(dict(scenario="both"), step).values())
            )
        self.assertTrue(all(np.isnan(v) for v in joint.labels(dict(scenario="both"), {}).values()))

    def test_early_trim_removes_later_sales(self):
        fixed = pd.DataFrame(
            [dict(gross=115, touch_s=33, touch_choice="trail", fill_choice="hold")]
        )
        sample = dict(
            idx=0,
            date="2023-01-04",
            scenario="normal",
            x=dict(val=1),
            now=23,
            paths={k: dict(gross=-6, first_s=26, exit_s=40) for k in ["lock", "close", "trail"]},
        )
        with patch.object(
            joint.m9_adapt, "fit_predict", return_value=pd.DataFrame({"choice": ["lock"]})
        ):
            frame, _ = joint.management([sample], {"normal": fixed})
            a = frame["normal"].iloc[0]
            self.assertEqual(a.gross, -6)
            self.assertTrue(pd.isna(a.fill_choice))
            self.assertTrue(pd.isna(a.touch_s))
            sample["now"] = 33
            with self.assertRaises(ValueError):
                joint.management([sample], {"normal": fixed})


@skipUnless(RESEARCH, "research dependencies")
class Trace(TestCase):
    def test_trace_keeps_stop_touch_and_extremes(self):
        from tools.m9_trace import sample

        move = np.zeros(600)
        move[19], move[22] = 3, -2
        result = sample(np.arange(600), move, move - 1, 20)
        values = {t: (value, stop) for t, value, stop in result}
        self.assertEqual(values[19], (300, 200))
        self.assertEqual(values[22], (-200, None))
        self.assertEqual(values[20], (0, -100))
        self.assertIn(599, values)


class Report(TestCase):
    def test_partials_reconcile_in_cents(self):
        r = dict(
            date="2023-01-03",
            plan="retest",
            side="1",
            entry_s="60.0",
            entry="4500",
            pts="5",
            touch_choice="",
            fill_choice="",
            idx="19",
            net="-0.01",
            first_s="120.0",
            first_net="10.01",
            first_reason="target",
            second_s="150",
            second_reason="target",
            second_net="20.02",
            exit_s="200",
            last_reason="trail",
            last_net="-30.04",
        )
        self.assertEqual(trade(r)[6], -1)
        r["net"] = "0.00"
        with self.assertRaises(ValueError):
            trade(r)
