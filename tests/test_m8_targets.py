"""Isolate the effect of changing a delayed profit target."""

from importlib.util import find_spec
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m8_targets as targets


@skipUnless(RESEARCH, "research dependencies")
class TargetTests(TestCase):
    def setUp(self):
        self.signals = pd.DataFrame(
            dict(
                date="2025-01-02",
                trigger=0,
                pts=6.25,
                target_pts=6.25,
                side=[1, -1],
                max_minutes=90,
            )
        )

    def test_only_profit_distance_changes(self):
        for name, width in zip(targets.MULTIPLES, (6.25, 9.5, 12.5, np.inf), strict=True):
            planned = targets.instructions(self.signals, name)
            self.assertTrue(planned.target_pts.eq(width).all())
            self.assertTrue(
                planned.drop(columns="target_pts").equals(self.signals.drop(columns="target_pts"))
            )
        self.assertTrue(self.signals.target_pts.eq(6.25).all())

    def test_first_target_versus_later_reversal(self):
        t = np.arange(0, 33, 3)
        movement = np.array([0, 0, 0, 6.25, 6, 9.5, 11, 3, -5, -6.25, -9])
        for name, answer in (
            ("base", ("target", 12, 30)),
            ("one_half", ("target", 18, 55)),
            ("two", ("stop", 30, -45)),
            ("uncapped", ("stop", 30, -45)),
        ):
            for row in targets.instructions(self.signals, name).itertuples():
                path = targets.risk.paths(t, 5000 + movement * row.side, row, 6)[0]
                self.assertEqual((path["reason"], path["exit_s"], path["gross"]), answer)
                self.assertEqual(path["stop"], 5000 - row.side * 6.25)

    def test_changed_entries_cannot_masquerade_as_target_effect(self):
        base = pd.DataFrame(
            dict(
                stop=[90, 90, 90],
                reason=["target", "target", "stop"],
                exit_s=[110, 200, 300],
                exit=[110, 110, 90],
                net=[46.28, 46.28, -53.72],
            )
        )
        later = base.copy()
        later.loc[0, ["reason", "exit_s", "exit", "net"]] = ["stop", 130, 90, -53.72]
        later.loc[1, ["exit_s", "exit", "net"]] = [255, 120, 96.28]
        checked = targets.target_changes(base, later)
        self.assertEqual((checked["target_to_loss"], checked["target_to_stop"]), (1, 1))
        self.assertEqual((checked["target_gain"], checked["target_giveback"]), (50, -100))
        later.loc[2, "exit_s"] = 301
        with self.assertRaises(ValueError):
            targets.target_changes(base, later)
