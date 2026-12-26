"""V15 geometry, chronological forecasts and matched economic labels."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m15_learn as m
    from tools.m15_learn import study


def row(day, *, s=1000, d=1, outcome=1, reason="time"):
    # H/2=1.875 rounds up to 2 points. Enter half a point below the center.
    visit = 100 - 0.5 * d
    mark = 100 + 2 * d * outcome if outcome else np.nan
    split = mark if outcome else 100 + d
    out = dict(
        date=day,
        s=s,
        d=d,
        stage=1,
        visit_s=s,
        visit=visit,
        level=100,
        excursion=3.75,
        atr=0.9,
        current_atr=0.9,
        pivot_s=s - 600,
        g_pullback_size=4,
        g_return_speed=1,
        g_return_eff=0.5,
        g_speed_change=0,
        g_eff_change=0,
        trigger=s + 15 if outcome else np.nan,
        mark=mark,
    )
    for p, lag in [("n", 6), ("z", 12)]:
        out[p + "_entry_s"] = s + lag if reason != "cancel" else np.nan
        out[p + "_entry"] = visit if reason != "cancel" else np.nan
        out[p + "_split"] = split if reason in ("time", "gap") else np.nan
        out[p + "_split_s"] = s + 15 + lag if outcome else s + 600
        out[p + "_split_reason"] = reason
    return out


@unittest.skipUnless(RESEARCH, "research dependencies")
class LearnTest(unittest.TestCase):
    def test_visit_filter_and_later_hit_or_timeout(self):
        day = "2020-01-02"
        a = pd.DataFrame(
            [
                row(day),
                row(day, d=-1),
                row(day, s=2000, outcome=-1),
                row(day, s=3000, outcome=0),
                row(day, s=4000, outcome=0, reason="gap"),
                row(day, s=5000, reason="cancel"),
                row(day, s=6000, reason="unresolved"),
                dict(row(day, s=7000), visit=102),
                dict(row(day), stage=2),
            ]
        )
        a.loc[0, ["trigger", "mark", "n_entry"]] = [1003, 102.25, 102.5]
        b = m.initial_visits(a).sort_values(["s", "d"], ascending=[True, False])
        self.assertEqual(len(b), 7)
        y = m.outcomes(b)
        self.assertEqual(
            y.q_result.tolist(), ["break", "break", "reject", "expiry", "unknown", "break", "break"]
        )
        np.testing.assert_allclose(y.bound_gross, [12.5, 12.5, -7.5, 7.5, np.nan, 12.5, 12.5])
        np.testing.assert_allclose(y.n_gross, [-2.5, 12.5, -7.5, 7.5, 7.5, 0, np.nan])
        self.assertEqual(y.q.iloc[3], 0.75)
        with self.assertRaises(ValueError):
            m.outcomes(b.assign(mark=100))

    def test_fair_walk_accuracy_without_profit(self):
        seed = [row(f"2020-01-{i + 1:02d}", outcome=1 if i < 3 else -1) for i in range(8)]
        data = pd.DataFrame(seed + [row("2021-01-04", d=d) for d in [-1, 1]])
        a, f = m.forecasts(data)
        self.assertEqual(f["2021"]["n"], 8)
        np.testing.assert_array_equal(a.b, [2, 2])
        np.testing.assert_array_equal(a.p0, [0.375, 0.375])
        np.testing.assert_allclose(a.p_hit, a.p0)
        np.testing.assert_allclose(a.direct_gross, 0, atol=1e-13)
        np.testing.assert_array_equal(a.hit_side, 0)
        np.testing.assert_array_equal(
            m.decision([1, -1, 1, -1], [3.72, -3.72, -3.73, -3.73]), [0, 0, -1, 1]
        )

    def test_labeled_ridge_and_logistic_score_equations(self):
        data = pd.DataFrame(
            [
                row("2020-01-02"),
                row("2020-01-03", outcome=0),
                row("2020-01-06", reason="gap", outcome=0),
                row("2020-01-07", reason="unresolved"),
            ]
        )
        a = data.join(m.outcomes(data))
        test = pd.DataFrame([row("2021-01-04")])[m.INPUT]
        scores, r = m.fit_predict(a, test, year=2021)
        self.assertEqual((r["n_bounded"], r["n_direct"], r["n_paired"]), (3, 3, 2))
        phase = 2 * np.pi * 1000 / 86400
        x = np.array([1, -0.25, 0, 0, 0, 0, 0, 0, 0, 0, np.sin(phase), np.cos(phase)])
        for key, y in [
            ("direct", [12.5, 7.5, 7.5]),
            ("paired_bound", [12.5, 7.5]),
            ("paired_direct", [12.5, 7.5]),
        ]:
            design = np.vstack([np.tile(x, (len(y), 1)), 40 * np.eye(len(x))])
            beta = np.linalg.lstsq(design, np.r_[y, np.zeros(len(x))], rcond=None)[0]
            np.testing.assert_allclose(r["coef"][key], beta, atol=1e-12)
        p = scores.p_hit.iat[0]
        beta = np.asarray(r["coef"]["hit"])
        self.assertAlmostEqual(np.log(p / (1 - p)), np.log(0.375 / 0.625) + x @ beta)
        np.testing.assert_allclose(x * (3 * p - 2.75) + 400 * beta, 0, atol=1e-8)
        self.assertLess(p, 0.5)
        self.assertGreater(scores.hit_gross.iat[0], 0)
        with self.assertRaises(ValueError):
            m.fit_predict(a.assign(date="2021-01-04"), test, year=2021)
        with self.assertRaises(ValueError):
            m.fit_predict(pd.concat([a, a]), test, year=2021)

    def test_live_outcomes_never_reach_current_predictions(self):
        base = [row("2020-01-02"), row("2021-01-04"), row("2025-01-03")]
        other = base.copy()
        other[1] = row("2021-01-04", outcome=-1)
        a, _ = m.forecasts(pd.DataFrame(base))
        b, _ = m.forecasts(pd.DataFrame(other))
        for key in ("p_hit", "hit_gross", "direct_gross", "paired_bound", "paired_direct"):
            self.assertEqual(a[key].iloc[0], b[key].iloc[0])
            self.assertNotEqual(a[key].iloc[1], b[key].iloc[1])

    def test_scoring_keeps_timeouts_and_priced_interruptions(self):
        days = ["2021-01-04", "2021-02-05", "2025-01-03"]
        rows = [
            row("2020-01-02"),
            row(days[0]),
            row(days[1], outcome=0, reason="gap"),
            row(days[2], reason="cancel"),
            row(days[2], s=2000, reason="unresolved"),
        ]
        _, report = study(pd.DataFrame(rows), days)
        json.dumps(report, allow_nan=False)
        a = report["all"]["normal"]
        self.assertEqual(report["all"]["bounded"]["n"], 3)
        self.assertEqual((a["common"]["n"], a["dollar_mse"]["n"], a["paired_mse"]["n"]), (3, 2, 1))
        self.assertAlmostEqual(a["common"]["follow"], (12.5 + 7.5 - 2 * 3.72) / 3)
        self.assertIsNone(a["direct_approved"]["priced"]["net"])
