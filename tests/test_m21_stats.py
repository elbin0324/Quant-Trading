"""Synthetic V21 paired contrasts. No model fitting or historical inputs."""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_stats as audit

DAYS = ["2024-12-02", "2024-12-03", "2025-01-03", "2025-02-03", "2025-02-04"]


def daily():
    rows = []
    for policy in audit.POLICIES:
        for delay in audit.DELAYS:
            for i, day in enumerate(DAYS):
                n = [0, 1, 3, 2, 1][i]
                cents = [0, -250, 600, 500, 150][i] * (delay // 6)
                if policy != "full_dynamic":
                    cents -= 100 * n
                rows.append(
                    dict(
                        policy=policy,
                        scenario=delay,
                        date=day,
                        net_cents=cents,
                        n=n,
                        matched_dynamic_cents=cents - 25 * n if policy in audit.MATCHED else None,
                    )
                )
    return pd.DataFrame(rows).astype(
        {k: "Int64" for k in ("net_cents", "n", "matched_dynamic_cents")}
    )


def forecasts():
    entries, paths, scores = [], [], []
    for i, d in enumerate((1, -1)):
        key = dict(date=DAYS[i + 1], s=4200)
        entries.append(dict(**key, d=d, r=12, ordinal=i + 1))
        row = dict(
            **key,
            base_common=0,
            base_direction=1,
            base_side=0,
            full_common=2.5,
            full_direction=7.5,
            full_side=d,
        )
        for delay, prefix in ((6, "n"), (12, "z")):
            for side, name in ((1, "long"), (-1, "short")):
                # A perfect entry forecast on both approach directions.
                gross = 1000 if side == d else -500
                action = side == d
                static = gross - audit.COST[delay]
                paths.append(
                    dict(
                        **key,
                        side=side,
                        delay=delay,
                        static_gross=gross,
                        static_net=static,
                        trail_net=static + (125 if action else 0),
                        touch_s=4250 if action else np.nan,
                    )
                )
                row[f"{prefix}_{name}_uplift"] = 1 if action else np.nan
                row[f"{prefix}_{name}_trail"] = int(action)
        scores.append(row)
    return [pd.DataFrame(x).iloc[::-1] for x in (entries, paths, scores)]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Comparisons(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit, "DRAWS", 100))
        self.enterContext(patch.object(audit, "SEED", 12))

    def test_annual_hurdle_is_a_strict_upper_bound(self):
        entries = pd.DataFrame(
            [
                dict(date=DAYS[0], s=4200, r=12, d=1),
                dict(date=DAYS[1], s=4200, r=13, d=-1),
                dict(date=DAYS[1], s=4700, r=94, d=1),
                dict(date=DAYS[2], s=4200, r=100, d=1),
            ]
        )
        # In 2024 the largest forecast per risk dollar just meets the fee at 12 ticks.
        # In 2025 all preferred forecasts are negative, so widening cannot help.
        scores = entries[audit.ID].assign(
            full_common=[0, 0, 0, -4], full_direction=[3.72, 0.5, 4, 0.25], full_side=[0, 0, 1, 0]
        )
        result = audit.hurdle(entries, scores)
        self.assertEqual(result["annual"]["2024"]["required_r_ticks"], 13)
        self.assertIsNone(result["annual"]["2025"]["required_r_ticks"])
        self.assertEqual(result["at_floor"]["approvals"], 0)
        self.assertEqual(result["ceiling_dates"], 1)
        self.assertEqual(result["ceiling_visits"], 2)
        self.assertEqual(result["above_ordinary_budget"], 1)
        with self.assertRaises(ValueError):
            audit.hurdle(entries, scores.assign(full_side=0))

    def test_inference_with_unequal_months_and_shared_draws(self):
        panel = daily().sample(frac=1, random_state=1)
        events, paths, scores = forecasts()
        result = audit.stats(DAYS, panel, events.iloc[::-1], paths, scores)
        json.dumps(result, allow_nan=False)
        book = result["books"]["full_dynamic"]["6"]
        self.assertEqual((book["n"], book["active"], book["one_to_three"]), (7, 4, 4))
        self.assertTrue(book["cadence"] and book["recent_cadence"])
        self.assertEqual(book["net"], 10)
        self.assertEqual(book["recent"], 12.50)
        self.assertEqual(book["without_best_year"], -2.50)
        self.assertEqual(book["without_best_two_dates"], -1)
        self.assertEqual(result["matched"]["comparisons"]["full_static"]["6"]["net"], -1.75)
        primary = result["primary"]
        self.assertEqual(primary["comparisons"]["full_static"]["6"]["net"], 7)
        # Independently index monthly rows (no resampling weights matrix).
        totals = np.array([[-2.5, -5, 1], [6, 12, 3], [6.5, 13, 3]])
        days = np.array([2, 1, 2])
        residuals = totals - days[:, None] * totals.sum(0) / days.sum()
        se = np.sqrt((residuals**2).sum(0) * 1.5) / days.sum()
        draws = np.random.default_rng(12).integers(0, 3, size=(100, 3))
        draws_max = (residuals[draws].sum(1) / days[draws].sum(1)[:, None] / se).max(1)
        q = float(np.quantile(draws_max, 0.95))
        self.assertAlmostEqual(primary["multiplier"], q)
        self.assertAlmostEqual(
            primary["comparisons"]["cash"]["6"]["simultaneous_lower"], 2 - q * se[0]
        )

    def test_unpriced_primary_withholds_entire_joint_family_only(self):
        panel = daily()
        use = panel.policy.eq("full_trail") & panel.scenario.eq(12) & panel.date.ge(DAYS[2])
        panel.loc[use, ["net_cents", "n"]] = pd.NA
        r = audit._portfolios(DAYS, panel)
        self.assertIsNone(r["books"]["full_trail"]["12"]["net"])
        self.assertIsNone(r["primary"]["all_positive_lower"])
        self.assertIsNone(r["primary"]["comparisons"]["cash"]["6"]["simultaneous_lower"])
        self.assertEqual(r["primary"]["comparisons"]["cash"]["6"]["net"], 10)
        self.assertTrue(r["matched"]["available"])
        panel.loc[use & panel.date.eq(DAYS[-1]), ["net_cents", "n"]] = [0, 0]
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, panel)

    def test_matched_unknown_and_no_variation(self):
        panel = daily()
        panel.loc[panel.policy.eq("full_static"), "matched_dynamic_cents"] = pd.NA
        panel.loc[panel.policy.eq("full_trail"), "net_cents"] = panel.loc[
            panel.policy.eq("full_dynamic"), "net_cents"
        ].to_numpy()
        r = audit._portfolios(DAYS, panel)
        self.assertFalse(r["matched"]["available"])
        self.assertTrue(r["primary"]["available"])
        self.assertFalse(r["primary"]["all_positive_lower"])
        comparison = r["primary"]["comparisons"]["full_trail"]["12"]
        self.assertEqual(comparison["net"], 0)
        self.assertIsNone(comparison["simultaneous_lower"])

    def test_missing_idle_dates_invalid_cents_and_duplicated_calendar(self):
        panel = daily()
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, panel.iloc[1:])
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, pd.concat((panel, panel.tail(1))))
        with self.assertRaises(ValueError):
            audit._validate_days(DAYS + [DAYS[-1]])
        panel = panel.astype({"net_cents": float})
        panel.loc[1, "net_cents"] += 0.1
        with self.assertRaises(ValueError):
            audit._portfolios(DAYS, panel)
        self.assertFalse(audit._cadence(np.array([0, 0, 2, 2])))
        self.assertFalse(audit._cadence(np.array([1, 1, 0])))
        self.assertTrue(audit._cadence(np.array([1, 1, 0, 2])))

    def test_unconditional_entry_and_management_scores(self):
        result = audit._diagnostics(DAYS, *forecasts())
        entry = result["entry"]
        self.assertEqual(entry["all"]["paired"], 2)
        self.assertEqual(entry["all"]["full"]["mse"], 0)
        self.assertEqual(entry["all"]["base"]["mse"], 48.5)
        self.assertEqual(entry["all"]["zero"]["mse"], 62.5)
        self.assertEqual(entry["repeat"]["full"]["realized_gross"], 10)
        self.assertEqual(entry["first"]["full_only"], 1)
        self.assertEqual(entry["all"]["disagreement_dates"], 2)
        for delay in ("6", "12"):
            m = result["management"][delay]
            self.assertEqual((m["sides"], m["reached"], m["paired"]), (4, 2, 2))
            self.assertEqual(m["mse"], 0.0625)
            self.assertEqual(m["zero_mse"], 1.5625)
            self.assertEqual(m["annual"]["2025"]["trail"], 1)

    def test_missing_labels_never_remove_prior_approvals(self):
        a, p, s = forecasts()
        affected = p.date.eq(DAYS[1]) & p.side.eq(1) & p.delay.eq(6)
        p.loc[affected, ["static_net", "static_gross"]] = np.nan
        r = audit._diagnostics(DAYS, a, p, s)
        self.assertEqual(r["entry"]["all"]["full"]["approvals"], 2)
        self.assertEqual(r["entry"]["all"]["paired"], 1)
        self.assertEqual(r["management"]["6"]["missing_pairs"], 1)
        self.assertIsNone(r["entry"]["first"]["full"]["mse"])
        s.loc[s.date.eq(DAYS[1]), "n_long_uplift"] = np.nan
        s.loc[s.date.eq(DAYS[1]), "n_long_trail"] = 0
        with self.assertRaises(ValueError):
            audit._diagnostics(DAYS, a, p, s)
        s.loc[s.date.eq(DAYS[1]), "z_long_uplift"] = np.nan
        s.loc[s.date.eq(DAYS[1]), "z_long_trail"] = 0
        self.assertEqual(
            audit._diagnostics(DAYS, a, p, s)["management"]["6"]["without_forecast"], 1
        )

    def test_broken_gates_or_missing_path(self):
        a, p, s = forecasts()
        for paths, scores in (
            (p.iloc[1:], s),
            (p, s.assign(full_side=0)),
            (p.assign(static_net=0), s),
            (p, s.assign(n_long_trail=1)),
            (p.assign(touch_s=4206), s),
        ):
            with self.assertRaises(ValueError):
                audit._diagnostics(DAYS, a, paths, scores)
