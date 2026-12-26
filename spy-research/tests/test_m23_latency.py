"""V23 execution attribution from independent reference prices."""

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
    from quant.m23_latency import audit

DAY, S, BASE = "2026-01-15", 60000, 24000
PRICES = {6: 2, 12: 2, 15: 16, 18: 21, 21: 9, 27: 5, 33: -10}


def sample(folder, side=1, fade=False, observations=None, end=1800, skip=()):
    direction = -side if fade else side
    v = {i: (i // 3) % 2 for i in range(-180, end + 1, 3) if i not in skip}
    v.update({-60: -9 if fade else -2, 0: 0})
    v.update(PRICES if observations is None else observations)
    times = sorted(v)
    ticks = [side * v[i] for i in times]
    raw = np.column_stack((np.array(times) + S, (BASE + np.array(ticks)) / 4))
    events = pd.DataFrame(
        [
            dict(
                date=DAY,
                s=S,
                d=direction,
                rule=side,
                r=12,
                mark=BASE,
                band=2,
                level_tick=BASE - 4 * side,
                sweep_s=S - 60,
                sweep_mark=BASE + side * v[-60],
            )
        ]
    )
    scores = events[["date", "s"]].assign(
        full_side=side,
        base_side=0,
        n_long_trail=1,
        n_short_trail=1,
        z_long_trail=1,
        z_short_trail=1,
    )
    p = paths(DAY, raw, events, horizon=1800)
    ledger, _, _ = replay([DAY], events, p, scores, lambda _: raw, deterministic=True)
    file = Path(folder) / "traces.json.gz"
    with gzip.open(file, "wt") as f:
        f.write(json.dumps([DAY, S, times, ticks]) + "\n")
    return events, p, ledger, file


@unittest.skipUnless(RESEARCH, "research extra")
class Latency(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name

    def test_distinguish_confirmation_lag_trigger_and_realized_movement(self):
        for side in (-1, 1):
            for fade in (True, False):
                report = audit(*sample(self.folder, side, fade))
                json.dumps(report, allow_nan=False)
                changes = report["sweep_to_decision_ticks"]
                self.assertEqual(changes["fade" if fade else "follow"]["total"], 9 if fade else 2)
                funded = report["funded"]["6"]
                self.assertEqual(funded["decision_to_entry_ticks"]["total"], 2)
                self.assertEqual(funded["actionable"], 1)
                trail = funded["by_reason"]["trail"]
                self.assertEqual(trail["threshold_ticks"]["total"], 10)
                self.assertEqual(trail["observation_overshoot_ticks"]["total"], -3)
                self.assertEqual(trail["trigger_to_exit_ticks"]["total"], -4)
                self.assertEqual(trail["gross_cents"], 375)
                self.assertEqual(trail["net_cents"], 3)
                pair = report["paired_funded_stress_minus_ordinary"]
                self.assertEqual(pair["entry_effect_cents"], 0)
                self.assertEqual(pair["exit_effect_cents"], -15 * 125)
                self.assertEqual(pair["fee_effect_cents"], -250)
                self.assertEqual(pair["net_change_cents"], -15 * 125 - 250)

    def test_stop_gap_target_and_late_trigger(self):
        for observed, reason, transit in [
            ({15: -15, 21: -24}, "stop", -9),
            ({15: 40, 21: 14}, "target", -26),
            ({1794: 40}, "time", None),
        ]:
            result = audit(*sample(self.folder, observations=observed))
            row = result["funded"]["6"]["by_reason"][reason]
            self.assertEqual(row["n"], 1)
            self.assertEqual(row["loss_over_r"], int(reason == "stop"))
            if transit is not None:
                self.assertEqual(row["trigger_to_exit_ticks"]["total"], transit)
        gap = audit(*sample(self.folder, observations={}, skip=(15, 18, 21, 24)))
        self.assertEqual(gap["funded"]["6"]["by_reason"]["gap"]["n"], 1)

    def test_unresolved_remains_unknown(self):
        result = audit(*sample(self.folder, observations={}, end=18))
        json.dumps(result, allow_nan=False)
        funded = result["funded"]["6"]
        self.assertEqual(funded["priced"], 0)
        self.assertEqual(funded["by_reason"]["unresolved"], {"n": 1})
        self.assertIsNone(result["paired_funded_stress_minus_ordinary"]["net_change_cents"])

    def test_trace_must_establish_direction_and_first_trigger(self):
        e, p, ledger, file = sample(self.folder)
        with self.assertRaises(ValueError):
            audit(e.assign(sweep_s=S - 63), p, ledger, file)
        with self.assertRaises(ValueError):
            audit(e, p, ledger.assign(exit=BASE), file)
        with self.assertRaises(ValueError):
            audit(e, p.assign(trail_floor=0), ledger, file)
        with gzip.open(file, "rt") as f:
            row = json.load(f)
        row[-1][row[-2].index(15)] = 45
        with gzip.open(file, "wt") as f:
            json.dump(row, f)
        with self.assertRaises(ValueError):
            audit(e, p, ledger, file)
