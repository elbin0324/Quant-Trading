from unittest import TestCase

from quant.m6c_score import score


class OfflineScore(TestCase):
    def setUp(self):
        self.model = dict(
            cutoff="2024-10-01",
            latest="2024-09-30",
            features=["a", "b"],
            mean=[0, 0],
            scale=[1, 1],
            pairs=[[0, 1]],
            plans={"touch": dict(intercept=0, coef=[0.02, 0.01, 0.005])},
        )
        self.row = dict(
            date="2025-01-02",
            s=55800,
            trigger=55800,
            window=1,
            plan="touch",
            pts=4,
            features={"a": 20, "b": 1},
            earlier_peaks={f"2024-11-{k + 1:02d}": k / 100 for k in range(20)},
        )

    def test_clipped_interaction_cost_and_threshold(self):
        result = score(self.model, self.row)
        self.assertAlmostEqual(result["score"], 0.11)
        self.assertAlmostEqual(result["threshold"], 0.0475)
        self.assertAlmostEqual(result["net_after_round_trip"], -1.52)
        self.assertTrue(result["exceeds_threshold"])
        self.assertFalse(result["clears_cost"])

    def test_reject_bad_clocks_and_peaks(self):
        for bad in (
            dict(trigger=100),
            dict(window=0),
            dict(earlier_peaks={}),
            dict(earlier_peaks={**self.row["earlier_peaks"], "2025-01-02": 100.0}),
            dict(features={"a": float("nan"), "b": 1.0}),
            dict(date="2026-01-02"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                score(self.model, self.row | bad)

    def test_reject_changed_reference(self):
        with self.assertRaises(ValueError):
            score(self.model, self.row | dict(reference=dict(score=9, threshold=0)))
