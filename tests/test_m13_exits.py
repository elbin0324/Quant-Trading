"""Matched exit comparisons include only pairs with known executions."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m13_account import route
    from quant.m13_execution import paths
    from tools.m13_exits import published, study


def offer(day, side, changes, duration=7200, at=55800):
    t = np.arange(0, duration + 1, 3)
    q = 5000 + (t % 2) * 0.25
    for second, move in changes.items():
        q[t == second] = 5000 + move
    event = pd.DataFrame(
        [
            dict(
                date=day,
                s=at - 20,
                trigger=at,
                d=1,
                stage=1,
                mark=5000,
                current_atr=1,
                edge_r=1,
                v13_side=side,
            )
        ]
    )
    return pd.concat([event, paths(day, np.c_[at + t, q], event)], axis=1)


@unittest.skipUnless(RESEARCH, "research extra")
class MatchedExits(unittest.TestCase):
    def setUp(self):
        self.days = [
            "2024-12-30",
            "2025-01-07",
            "2025-01-08",
            "2025-01-09",
            "2025-01-10",
            "2025-01-13",
        ]
        self.panel = pd.concat(
            [
                offer(self.days[0], -1, {60: 8, 63: 10, 66: 10, 600: -3, 7200: -5}),
                offer(
                    self.days[1],
                    1,
                    {60: 9, 63: 10, 66: 10, 69: 2, 72: 1, 75: 1, 600: 2, 7200: 7},
                    at=48000,
                ),
                offer(self.days[2], 1, {60: -8, 63: -8, 66: -8}, duration=90),
                offer(self.days[3], 1, {600: 1}, duration=603),
                offer(self.days[4], -1, {}, duration=3),
            ],
            ignore_index=True,
        )
        self.ledger = pd.concat(
            [route(self.panel, "model", s) for s in ("normal", "both")], ignore_index=True
        )

    def test_paired_support_and_short_fee(self):
        result = study(self.panel.iloc[::-1], self.ledger, self.days)
        json.dumps(result, allow_nan=False)
        r = result["normal"]["all"]
        self.assertEqual(
            (r["base"]["n"], r["base"]["unresolved"], r["base"]["canceled"]), (3, 1, 1)
        )
        self.assertEqual((r["cash"]["n"], r["outside_cash"]["n"]), (2, 1))
        self.assertEqual((r["base"]["overruns"], r["base"]["max_overrun"]), (1, 10))
        self.assertEqual((r["fixed"]["n"], r["fixed"]["missing_alternative"]), (2, 1))
        self.assertEqual(r["fixed"]["net"], 52.56)
        self.assertEqual(r["fixed"]["change"], 75)
        self.assertEqual(r["fixed"]["mean_daily_change"], 12.5)
        self.assertEqual(r["fixed"]["on_primary_stops"]["profitable"], 1)
        self.assertEqual(r["quick"]["alternative_only"], 1)
        self.assertEqual(r["quick"]["change"], -25)
        self.assertEqual(r["target"]["change"], 15)
        self.assertEqual(r["trail"]["change"], -30)
        self.assertEqual(result["both"]["all"]["fixed"]["net"], 47.56)
        self.assertEqual(result["normal"]["recent"]["fixed"]["change"], 0)

    def test_idle_account_and_reject_invalid_matches(self):
        r = study(self.panel, self.ledger.iloc[:0], self.days)
        self.assertEqual(r["normal"]["all"]["base"]["n"], 0)
        self.assertIsNone(r["normal"]["recent"]["target"]["ci_per_day"])
        json.dumps(r, allow_nan=False)
        for panel in [
            self.panel.iloc[1:],
            pd.concat([self.panel, self.panel]),
            self.panel.assign(n_short_quick_net=0),
        ]:
            with self.assertRaises(ValueError):
                study(panel, self.ledger, self.days)
        with self.assertRaises(ValueError):
            study(self.panel, self.ledger.assign(entry=123), self.days)

    def test_public_replay(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "summary.json").write_text(json.dumps(dict(days=self.days)))
            self.panel.to_csv(root / "offers.csv.gz", index=False)
            self.ledger.to_csv(root / "ledger.csv.gz", index=False)
            self.assertEqual(published(root), study(self.panel, self.ledger, self.days))
