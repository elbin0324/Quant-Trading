import unittest

import numpy as np
import pandas as pd

from tools.m8_snapshots import (
    CLOSE,
    Snapshot,
    basis,
    clocks,
    matches,
    means,
    pair,
    peaks,
    summarize,
)


class SnapshotTests(unittest.TestCase):
    def test_lag_only_ages_observation(self):
        self.assertEqual(
            clocks("2026-10-01", "2026-10-01 13:45:00", "2026-10-01T13:45:41+00:00"),
            ("delayed", 55800, 56801),
        )
        regime, market, ready = clocks(
            "2026-12-01", "2026-12-01T14:30:00.750+00:00", "2026-12-01T14:30:00+00:00"
        )
        self.assertEqual((regime, market, ready), ("current", 55800.75, 55860.75))
        with self.assertRaises(ValueError):
            clocks("2026-10-01", "2026-10-01 13:45:00", "2026-10-01 13:45:41")

    def test_contact_lock_ignores_late_data_and_rejects_stale_pair(self):
        a, b, c = [
            Snapshot("current", t, t + 90, 700, pd.DataFrame()) for t in (56000, 56900, 57800)
        ]
        self.assertEqual(pair([a, b, c], 57890), (a, b))
        self.assertEqual(pair([a, b, c], 57891), (b, c))
        self.assertEqual(pair([a, b, c], 59901), "stale")
        self.assertEqual(pair([a, b, c], 56990), "missing_pair")
        c.market = 58900
        c.ready = 58960
        self.assertEqual(pair([a, b, c], 59000), "incompatible_pair")

    def test_strike_rotation_does_not_turn_into_growth(self):
        contracts = pd.DataFrame(
            dict(dte=0, strike=np.arange(698, 703), iv=0.2, oi=[1, 1, 20, 1, 1])
        )
        old = Snapshot("current", CLOSE - 3600, CLOSE - 3500, 700, contracts)
        new = Snapshot("current", CLOSE - 2700, CLOSE - 2600, 700, contracts.copy())
        day = "2026-12-03"
        self.assertIsNone(peaks(day, old, new, "days_1_7"))
        result = peaks(day, old, new, "same_day")
        self.assertGreater(result["spot_time"], 0)
        self.assertEqual(result["volatility"], 0)
        self.assertEqual(result["interest"], 0)
        new.chain.loc[3, "oi"] = 2000
        rotated = peaks(day, old, new, "same_day")
        self.assertEqual(rotated["latest"], 701)
        self.assertEqual(rotated["mechanical"], 700)
        self.assertEqual(rotated["total"], result["total"])
        new.chain = new.chain.iloc[1:]
        self.assertIsNone(peaks(day, old, new, "same_day"))

    def test_projection_uses_no_contact_or_later_mark(self):
        clocks = np.arange(55940, 56012, 3)
        es = 7100 + 0.25 * np.arange(len(clocks))
        spy = (es - 40) / 10
        tape = np.column_stack([clocks, es])
        spy[clocks >= 56000] = np.nan
        self.assertEqual(basis(tape, spy, 56000), 40)
        self.assertIsNone(basis(tape, spy, 56003))

    def test_greedy_pairing_respects_price_independent_constraints(self):
        a = pd.DataFrame(
            dict(
                date=["2026-12-03"] * 6 + ["2026-12-04"],
                s=[56000, 56010, 56020, 56030, 56100, 56200, 56000],
                trigger=[56020, 56050, 56070, 56120, 56150, 56250, 56050],
                latest_near=[False, False, False, False, True, True, True],
                family=[1, 1, 1, 1, 1, 1, 1],
                side=[1, 1, -1, 1, 1, 1, 1],
                pts=[10, 16, 10, 10, 10, 10, 10],
            )
        )
        self.assertEqual(matches(a), {4: 0, 5: 3})

    def test_cancellations_cost_nothing_and_unresolved_pairs_are_excluded(self):
        a = pd.DataFrame(
            dict(
                date=["2026-12-03"] * 3,
                side=[1, -1, 1],
                pts=[10] * 3,
                gross=[0, -50, np.nan],
                reason=["cancel", "lower", "unresolved"],
                control=[np.nan, np.nan, 1],
                mechanical_near=[False, False, False],
                latest_near=[False, False, True],
                mechanical_ahead=[True] * 3,
                latest_ahead=[False] * 3,
                age=[100] * 3,
                lag=[80] * 3,
                prior=[56000] * 3,
                market=[56900] * 3,
                mechanical=[700] * 3,
                latest=[700] * 3,
                spot_time=[1.0] * 3,
                volatility=[2.0] * 3,
                interest=[0.0] * 3,
                total=[3.0] * 3,
            )
        )
        result = summarize(a)
        self.assertEqual(result["paired"]["unresolved_pairs"], 1)
        self.assertEqual(result["observation_pairs"], 1)
        self.assertEqual(result["gates"]["all"]["n"], 2)
        self.assertAlmostEqual(result["gates"]["all"]["mean_net"], 23.14)
        self.assertAlmostEqual(result["gates"]["update_ahead"]["mean_net"], -23.14)
        self.assertIsNone(result["gates"]["all"]["net_ci"])

    def test_bootstrap_keeps_whole_days(self):
        days = np.repeat(np.arange(5), 2)
        values = np.tile([-50, 50], 5)
        self.assertEqual(means(days, values, values)["net_ci"], [0, 0])
