"""Offline attribution checks with a small fit whose contributions are known."""

import unittest

from quant.m7_score import score

MODEL = dict(
    columns=["a", "b"],
    mean=[1, -2],
    scale=[2, 1],
    intercept=0.01,
    coef=[0.02, -0.03],
)


class Attribution(unittest.TestCase):
    def test_column_alignment_clipping_and_dollar_scale(self):
        result = score(MODEL, {"b": -20, "a": 30}, 10, 0)
        self.assertEqual([term.z for term in result.terms], [4, -4])
        self.assertEqual([term.dollars for term in result.terms], [4, 6])
        self.assertEqual(result.intercept, 0.5)
        self.assertEqual(result.gross, 10.5)
        self.assertEqual(result.side, 1)

    def test_short_and_strict_cost_screen(self):
        values = {"a": 1, "b": 2}
        result = score(MODEL, values, 10, 1)
        self.assertEqual(result.gross, -5.5)
        self.assertEqual(result.side, -1)
        self.assertEqual(score(MODEL, values, 10, 5.5 - 3.72).side, 0)
        self.assertEqual(score(MODEL, values, 6, 0).side, 0)

    def test_bad_predictors_and_scaling(self):
        values = {"a": 1, "b": 2}
        for model, inputs in (
            (MODEL, {"a": 1}),
            (MODEL, dict(values, b=float("nan"))),
            (dict(MODEL, scale=[1, 0]), values),
            (dict(MODEL, coef=[1]), values),
            (dict(MODEL, columns=["b", "b"]), values),
        ):
            with self.subTest(model=model, inputs=inputs), self.assertRaises(ValueError):
                score(model, inputs, 10, 0)
