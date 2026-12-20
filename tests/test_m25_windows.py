"""Reset only at a new monthly start. Check memoized dates against direct replay."""

import json
import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(n) for n in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m25_windows import windows

S = 60000
DAYS = [f"{y}-{m:02d}-08" for y in range(2021, 2027) for m in range(1, 13)]


def fixture(missing=None):
    source = {}
    events, panels = [], []
    # First gap leaves one unit affordable. The next date's large reserve
    # fails both the ordinary cap and the floor only on the earliest start.
    cases = ((0, 88, -7870), (1, 150, 0), (2, 12, 0), (11, 12, 0), (12, 12, 0), (71, 12, 0))
    for index, r, jump in cases:
        day = DAYS[index]
        clocks = np.arange(0, 90 if missing == index else 1801, 3)
        dp = (clocks // 3) % 2
        if jump:
            dp[clocks >= 15] = jump
        else:
            dp[(clocks >= 15) & (clocks <= 24)] = 14
            dp[clocks == 1800] = 7
        raw = np.column_stack([S + clocks, (24000 + dp) / 4])
        source[day] = raw
        e = pd.DataFrame([dict(date=day, s=S, d=1, r=r, mark=24000)])
        events.append(e)
        panels.append(paths(day, raw, e, horizon=1800))
    e = pd.concat(events, ignore_index=True)
    p = pd.concat(panels, ignore_index=True)
    s = e[["date", "s"]].assign(
        full_side=1, base_side=0, n_long_trail=1, n_short_trail=1, z_long_trail=1, z_short_trail=1
    )
    return e, p, s, source.__getitem__


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class RollingCapital(unittest.TestCase):
    def test_rolling_against_independent_replays_at_boundary_dates(self):
        inputs = fixture()
        e, p, s, loader = inputs
        for primary in ("full_dynamic", "full_static"):
            result = windows(DAYS, *inputs, primary)
            json.dumps(result, allow_nan=False)
            self.assertEqual(len(result["starts"]), 61)
            policies = result["policies"]
            self.assertEqual(len(policies), 4)
            for start in (0, 1, 2, 12, 60):
                dates = DAYS[start : start + 12]
                sample = [f[f.date.isin(dates)] for f in (e, p, s)]
                _, _, direct = replay(dates, *sample, loader, deterministic=True)
                for name, delay in policies.items():
                    for z, info in delay.items():
                        observed = info["windows"][start]
                        book = direct["policies"][name][z]
                        self.assertEqual(observed["days"], 12)
                        self.assertEqual(observed["end"], dates[-1])
                        self.assertEqual(observed["partial"], start == 60)
                        self.assertEqual(observed["floor_blocks"], book["routing"].get("floor", 0))
                        for field in (
                            "contracts",
                            "n",
                            "net_cents",
                            "gross_cents",
                            "marked_drawdown_cents",
                        ):
                            self.assertEqual(observed[field], book[field])
            first = policies[primary]["6"]
            self.assertEqual(first["summary"]["complete"], 60)
            self.assertEqual(first["summary"]["available"], 60)
            self.assertEqual(first["windows"][0]["floor_blocks"], 1)
            self.assertEqual(first["windows"][1]["floor_blocks"], 0)
            self.assertEqual(first["windows"][60]["n"], 1)

    def test_unknown_only_invalidates_starts_containing_that_exposure(self):
        result = windows(DAYS, *fixture(missing=2), "full_static")
        info = result["policies"]["full_static"]["6"]
        self.assertEqual(info["summary"]["available"], 57)
        self.assertIsNone(info["summary"]["median_net_cents"])
        self.assertIsNone(info["windows"][2]["floor_blocks"])
        self.assertTrue(info["windows"][3]["available"])
        result = windows(DAYS, *fixture(missing=71), "full_static")
        info = result["policies"]["full_static"]["6"]
        self.assertEqual(info["summary"]["available"], 60)
        self.assertIsNotNone(info["summary"]["median_net_cents"])
        self.assertFalse(info["windows"][-1]["available"])

    def test_reject_missing_month_and_nonprimary_rule(self):
        inputs = fixture()
        with self.assertRaises(ValueError):
            windows(DAYS[:-1], *inputs, "full_dynamic")
        with self.assertRaises(ValueError):
            windows(DAYS, *inputs, "full_split240")
