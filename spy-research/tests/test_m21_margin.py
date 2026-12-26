"""Independent preferred-side and account-free V21 attribution examples."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_margin import explain


def sample():
    events = pd.DataFrame(
        dict(date="2021-01-06", s=[10, 20, 30, 40, 50], d=[1, -1, 1, 1, -1], r=12, mark=20000)
    )
    scores = events[["date", "s"]].assign(
        full_common=[0, 0, 0, -2, 6],
        full_direction=[5, 5, -3.72, 2, 0],
        full_side=[1, -1, 0, 0, 0],
        n_long_trail=[1, 0, 0, 0, 0],
        n_short_trail=0,
        z_long_trail=0,
        z_short_trail=0,
    )
    paths = []
    for t in events.s:
        for delay, fee in ((6, 372), (12, 622)):
            for side in (1, -1):
                gross = {10: (1250, -750), 20: (-625, 875)}.get(t, (500, -500))[int(side == -1)]
                paths.append(
                    dict(
                        date="2021-01-06",
                        s=t,
                        delay=delay,
                        side=side,
                        entry=20001 + int(t == 20),
                        entry_gap=False,
                        static_gap=t == 20 and side == 1 and delay == 12,
                        trail_gap=False,
                        static_gross=gross,
                        static_net=gross - fee,
                        trail_net=gross + 500 - fee,
                    )
                )
    return events, pd.DataFrame(paths), scores


@unittest.skipUnless(RESEARCH, "research dependencies")
class Margin(unittest.TestCase):
    def test_bands_exact_accounting_and_common_support(self):
        e, p, s = sample()
        result = explain(e, p[::-1], s[::-1])
        json.dumps(result, allow_nan=False)
        bands = result["bands"]
        self.assertEqual(
            [bands[k]["n"] for k in ("tie", "nonpositive", "positive", "approved")], [1, 1, 1, 2]
        )
        b = bands["approved"]
        self.assertEqual((b["paired"], b["clean"], b["long"], b["follow"]), (2, 1, 1, 2))
        first = b["6"]
        self.assertAlmostEqual(first["lag"], -0.625)
        self.assertAlmostEqual(first["gross"], 10.625)
        self.assertAlmostEqual(first["common"], 1.875)
        self.assertAlmostEqual(first["direction"], 8.75)
        self.assertAlmostEqual(first["drift"], 0)
        self.assertAlmostEqual(first["uplift"], 2.5)
        self.assertAlmostEqual(first["net"], 10.625 + 2.5 - 3.72)
        self.assertAlmostEqual(b["12"]["net"], 10.625 - 6.22)
        self.assertAlmostEqual(b["continuous"]["6"]["timing"], 0)
        self.assertAlmostEqual(b["continuous"]["6"]["drift"], 10)
        self.assertEqual(bands["positive"]["6"]["gross"], -5)

    def test_missing_payoff_on_either_clock_excludes_both(self):
        e, p, s = sample()
        p.loc[(p.s == 10) & (p.side == 1) & (p.delay == 6), "trail_net"] = np.nan
        p.loc[(p.s == 20) & (p.side == 1) & (p.delay == 12), ["static_gross", "static_net"]] = (
            np.nan
        )
        b = explain(e, p, s)["bands"]["approved"]
        self.assertEqual((b["n"], b["paired"], b["missing"]), (2, 0, 2))
        self.assertIsNone(b["6"]["net"])
        self.assertIsNone(b["12"]["gross"])

    def test_decision_and_cost_checks(self):
        e, p, s = sample()
        with self.assertRaises(ValueError):
            explain(e, p, s.assign(full_side=0))
        with self.assertRaises(ValueError):
            explain(e, p.assign(static_net=p.static_net + 1), s)
        with self.assertRaises(ValueError):
            explain(e, p.iloc[:-1], s)
