"""Hand-check the opportunity arithmetic separately from detection and training."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m12_challenge as m


def row(s, entry, long, short, *, gate=True, wait=False, later=False, side=1):
    # Prices are bookkeeping fixtures for the identity gross = 5 * side * change.
    selected = side if gate else 0
    r = dict(
        date="2025-01-02",
        s=s,
        d=1,
        stage=int(later),
        trigger=s + 30 * later,
        pts=3,
        x_clock_cash=1,
        x_level_near=int(s == 1),
        placebo_level_near=int(s == 2),
        p_long=(1 if gate else -1) if side == 1 else -2,
        p_short=(1 if gate else -1) if side == -1 else -2,
        best_side=side,
        trade_side=selected,
        geom_side=-1,
        geom_long=-2,
        geom_short=-1,
        p_wait=np.nan if later else (2 if wait else -1),
        wait=wait,
        v12_side=0 if wait else selected,
    )
    for prefix, fee in (("n_", 3.72), ("z_", 6.22)):
        r[prefix + "entry"] = entry
        r[prefix + "fixed_reason"] = "time" if np.isfinite(entry) else "cancel"
        r[prefix + "fixed_gross"] = long
        for k, gross, sign in (("long_", long, 1), ("short_", short, -1)):
            r[prefix + k + "exit"] = entry + sign * gross / 5
            r[prefix + k + "gross"] = gross
            r[prefix + k + "net"] = round(gross - fee, 2) if np.isfinite(entry) else 0
    return r


@unittest.skipUnless(RESEARCH, "research dependencies")
class Challenge(unittest.TestCase):
    def test_wait_changes_timing_side_and_participation(self):
        data = pd.DataFrame(
            [
                row(1, 100, 20, -15, wait=True),
                row(1, 102, -15, 15, later=True, side=-1),
                row(2, 100, 10, -10, wait=True),  # interrupted watch
                row(3, 100, -5, 5, gate=False, wait=True),
                row(3, 95, 20, -15, later=True),
                row(4, np.nan, 0, 0, gate=False),  # cancelled if forced
            ]
        )
        result = m.study(data)
        json.dumps(result, allow_nan=False)
        normal = result["normal"]["all"]
        self.assertEqual((normal["parents"], normal["waits"], normal["waits_absent"]), (4, 3, 1))
        self.assertAlmostEqual(normal["wait"]["selected"]["realized"], (35 - 2 * 3.72) / 3)
        gated = normal["vs_gated"]
        shared = gated["delayed_both"]
        self.assertEqual((shared["entry"], shared["exit"], shared["side"]), (-10, -25, 30))
        self.assertEqual(shared["net"], -5)
        self.assertEqual(gated["removed"]["n"], 1)
        self.assertAlmostEqual(gated["added"]["net"], 16.28)
        self.assertAlmostEqual(gated["per_parent"]["net"], (-5 - 10 + 20) / 4)
        forced = normal["vs_forced"]["per_parent"]
        self.assertAlmostEqual(forced["saved_cost"], 3.72 / 4)
        self.assertAlmostEqual(forced["gross"], (-5 - 10 + 25) / 4)
        stress = result["both"]["all"]["vs_forced"]["per_parent"]
        self.assertAlmostEqual(stress["saved_cost"], 6.22 / 4)
        self.assertEqual(normal["levels"]["daily"]["spread"], 10)

    def test_exact_assignment_preserves_side_and_wait_counts(self):
        a = pd.DataFrame(
            dict(
                date=["2024-12-02"] * 3 + ["2025-01-02"],
                d=[1] * 4,
                x_clock_cash=[1] * 4,
                long_net=[3, 12, -3, 900],
                short_net=[-4, 6, 1, 200],
            )
        )
        result = m._shuffle(
            a,
            m.Months(a.date),
            np.array([1, 2, 0, -1]),
            np.ones(4, bool),
            np.array([0, 18, 0, 3000]),
        )
        self.assertEqual((result["cells"], result["varied_cells"]), (2, 1))
        self.assertEqual(result["varied"]["actual"], 7)
        self.assertAlmostEqual(result["varied"]["placebo"], (4 + 6) / 3)
        self.assertAlmostEqual(result["all"]["lift"], (21 - 4 - 6) / 4)
        self.assertIsNone(result["varied"]["lift_ci"])

    def test_exploratory_forced_timing_leaves_both_cost_gates_unchanged(self):
        data = pd.DataFrame(
            [
                row(1, 100, 20, -15, gate=False),
                row(1, 102, -15, 15, gate=False, later=True, side=-1),
                row(2, 100, 10, -10, gate=False),
            ]
        )
        normal = m.study(data)["normal"]["all"]
        self.assertEqual(normal["vs_gated"]["per_parent"]["net"], 0)
        control = normal["exploratory"]["later_vs_now"]
        self.assertEqual(control["removed"]["n"], 1)
        self.assertEqual(control["delayed_both"]["timing"], -35)
        self.assertEqual(control["delayed_both"]["side"], 30)
        self.assertAlmostEqual(control["per_parent"]["net"], (-5 - 6.28) / 2)

    def test_unresolved_counterfactual_is_not_a_zero_or_a_fee(self):
        data = pd.DataFrame(
            [
                row(1, 100, 20, -15, wait=True),
                row(1, 102, np.nan, 15, later=True, side=-1),
                row(2, 100, np.nan, -15, gate=False),
            ]
        )
        normal = m.study(data)["normal"]["all"]
        forced = normal["vs_forced"]
        self.assertEqual((forced["unresolved"], forced["missing_same_side"]), (1, 1))
        self.assertEqual(forced["paired"]["net"], -5)
        self.assertIsNone(forced["per_parent"]["net"])
        self.assertEqual(normal["vs_gated"]["per_parent"]["n"], 1)
        self.assertEqual(normal["wait"]["selected"]["realized"], 11.28)
        self.assertEqual(normal["shuffles"]["recheck"]["unresolved"], 1)

    def test_idle_decisions_missing_rechecks_and_ties(self):
        data = pd.DataFrame([row(3, 100, -15, -15, gate=False)])
        result = m.study(data)["normal"]["all"]
        self.assertEqual(result["direction"]["accuracy"], 0.5)
        self.assertEqual(result["direction"]["coin_gross"], -15)
        self.assertEqual(result["direction"]["advantage"], 0)
        self.assertEqual(result["wait"]["all"]["realized"], 0)
        self.assertEqual(result["shuffles"]["recheck"]["all"]["n"], 0)
        self.assertIsNone(result["levels"]["daily"]["spread"])

    def test_month_draws_use_ratio_and_retain_pairs(self):
        dates = pd.Series(["2024-02-01", "2024-02-02", "2024-03-01"])
        out = m.Months(dates).means(np.ones(3, bool), x=[0, 2, 5], y=[2, 0, -3])
        self.assertEqual(out["x_ci"], [1, 5])
        self.assertEqual(out["y_ci"], [-3, 1])
        self.assertAlmostEqual(out["x"], 7 / 3)

    def test_ambiguous_or_orphan_rows_fail(self):
        data = pd.DataFrame([row(1, 100, 20, -15, later=True)])
        with self.assertRaisesRegex(ValueError, "Orphan"):
            m.study(data)
        with self.assertRaisesRegex(ValueError, "one row"):
            m.study(pd.concat([data, data]))

    def test_replay_replaces_scores_by_key_without_changing_geometry_or_prices(self):
        offers = pd.DataFrame([row(1, 100, 20, -15), row(2, 100, -15, 10)])
        scores = offers.iloc[::-1].assign(p_long=[0.25, 0.50], geom_long=99, n_long_gross=-99)
        joined = m._replace_scores(offers, scores)
        self.assertEqual(joined.p_long.tolist(), [0.50, 0.25])
        self.assertEqual(joined.geom_long.tolist(), [-2, -2])
        self.assertEqual(joined.n_long_gross.tolist(), [20, -15])
        with self.assertRaisesRegex(ValueError, "decision keys"):
            m._replace_scores(offers, scores.assign(trigger=3))
        with self.assertRaisesRegex(ValueError, "decision keys"):
            m._replace_scores(offers, scores.iloc[:1])
        with self.assertRaises(pd.errors.MergeError):
            m._replace_scores(offers, pd.concat([scores, scores]))
