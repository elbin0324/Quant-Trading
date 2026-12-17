import json
import unittest
from datetime import date, timedelta
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np

    from quant.sp_attribution import _paired_draws, analyze


def synthetic():
    """Invent six sequences per month, spanning both levels and the split boundaries."""
    events = []
    for year in (2010, 2019, 2020, 2022, 2023, 2024, 2025):
        for month in range(1, 13):
            first = date(year, month, 1)
            monday = first + timedelta(days=(-first.weekday()) % 7)
            for i in range(6):
                high_volume = i in (3, 5)
                retest = i in (4, 5)
                events.append(
                    dict(
                        date=(monday + timedelta(days=i + 2 * (i // 5))).isoformat(),
                        minute=45 + month,
                        level="opening" if month % 2 else "prior",
                        side=1 if month % 3 else -1,
                        volatility=55.0,
                        approach=month / 3,
                        penetration=0.5,
                        reclaim=i >= 1,
                        push=i >= 2,
                        high_volume=high_volume,
                        volume_rank=0.9 if high_volume else 0.4 if i >= 2 else 0.0,
                        retest=retest,
                        return_bps=7.0 if high_volume and retest else -1.0,
                    )
                )
    return events


@unittest.skipUnless(RESEARCH, "install the optional research dependencies")
class Attribution(unittest.TestCase):
    def test_common_panel_cumulative_and_step_comparisons(self):
        rows = synthetic()
        result = analyze(rows)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["event_counts"], {"train": 144, "validation": 144, "test": 216})
        self.assertEqual(result["bootstrap"]["active_months"], 36)
        self.assertEqual(result["bootstrap"]["valid_draws"], 5000)
        models = result["models"]
        self.assertEqual(len(models), 6)
        self.assertEqual(models[0]["interval"], [0, 0])
        self.assertEqual(models[0]["improvement"], 0)
        for i, model in enumerate(models):
            self.assertAlmostEqual(
                model["improvement"],
                models[0]["test_rmse"] ** 2 - model["test_rmse"] ** 2,
            )
            self.assertAlmostEqual(
                model["step_improvement"],
                models[max(0, i - 1)]["test_rmse"] ** 2 - model["test_rmse"] ** 2,
            )
        self.assertGreater(models[-1]["step_interval"][0], 0)
        self.assertLess(models[-1]["test_rmse"], 0.2)
        self.assertEqual(result, analyze(rows[::-1]))

    def test_validation_changes_cannot_affect_test_predictions_or_scaling(self):
        rows = synthetic()
        original = analyze(rows)
        for row in rows:
            if "2020" <= row["date"] < "2023":
                row.update(return_bps=-2500.0, approach=1e7, volatility=1e7)
        revised = analyze(rows)
        for a, b in zip(original["models"], revised["models"], strict=True):
            self.assertNotEqual(a.pop("validation_rmse"), b.pop("validation_rmse"))
            self.assertEqual(a, b)

    def test_frozen_training_intercept_and_out_of_window_rows(self):
        rows = synthetic()
        for row in rows:
            row["return_bps"] = 4 if row["date"] < "2020" else 7 if row["date"] < "2023" else -1
        rows += [dict(rows[0], date=f"{year}-01-02", return_bps=1000) for year in (2009, 2026)]
        for model in analyze(rows)["models"]:
            self.assertAlmostEqual(model["validation_rmse"], 3)
            self.assertAlmostEqual(model["test_rmse"], 5)
            self.assertEqual(model["interval"], [0, 0])

    def test_penalty_and_scaling_match_closed_form_for_one_informative_feature(self):
        rows = synthetic()
        for i, row in enumerate(rows):
            # Balanced within each training month. All other controls are
            # orthogonal to the outcome. The test feature is deliberately skewed.
            reclaim = i % 2 == 0 or row["date"] >= "2023"
            row.update(
                reclaim=reclaim,
                push=False,
                volume_rank=0.0,
                high_volume=False,
                retest=False,
                return_bps=5 if reclaim else -5,
            )
        control, *with_reclaim = analyze(rows)["models"]
        self.assertAlmostEqual(control["test_rmse"], 5)
        for model in with_reclaim:
            self.assertAlmostEqual(model["test_rmse"], 5 - 5 / 1.01)

    def test_paired_calendar_blocks_preserve_counts_and_wrap_around(self):
        # Deliberately uneven counts, including empty months.
        month = np.repeat(np.arange(36), np.arange(36) % 4)
        values = month.astype(float) ** 2
        draws = _paired_draws(month, np.column_stack([values, -values]))
        np.testing.assert_array_equal(draws[:, 0], -draws[:, 1])
        starts = np.random.default_rng(37517).integers(36, size=(50, 12))
        self.assertIn(35, starts)
        for i, row in enumerate(starts):
            sampled = [
                values[month == (start + offset) % 36] for start in row for offset in range(3)
            ]
            self.assertAlmostEqual(draws[i, 0], np.concatenate(sampled).mean())

    def test_bad_events_fail_instead_of_dropping_hard_to_score_outcomes(self):
        rows = synthetic()
        for change in (
            {"return_bps": float("nan")},
            {"penetration": float("inf")},
            {"minute": 377},
            {"side": 0},
            {"level": "future"},
            {"push": "false"},
            {"volume_rank": 0.2},
            {"volume_rank": -1},
            {"volume_rank": 1.1},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze([dict(rows[0], **change), *rows[1:]])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            analyze([*rows, rows[0]])
        with self.assertRaisesRegex(ValueError, "training, validation and test"):
            analyze([row for row in rows if row["date"] < "2023"])
