"""The follow-up uses three predictable terms, only on level events."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m14_reaction import FEATURES, features


def sample():
    return pd.DataFrame(
        dict(
            trigger=[55799, 55800, 79000, 80000],
            f_rule=[1, -1, 1, -1],
            f_night=[1.5, 1.5, 0, -2.5],
            f_cash=[0, 0, 1.25, -1.25],
            f_breadth=[-1.5, -1.5, 0.5, 0],
            f_acceptance=[1, -1, 0, -2],
        ),
        index=[7, 2, 4, 8],
    )


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ReactionTerms(unittest.TestCase):
    def test_cash_switch_and_alignment(self):
        frame = sample()
        x = features(frame)
        self.assertEqual(FEATURES, ("aligned_drift", "aligned_breadth", "acceptance"))
        self.assertEqual(tuple(x.columns), FEATURES)
        self.assertTrue(frame.index.equals(x.index))
        self.assertEqual(x.aligned_drift.tolist(), [1.5, 0, 1.25, 1.25])
        self.assertEqual(x.aligned_breadth.tolist(), [-1.5, 1.5, 0.5, 0])
        self.assertEqual(x.acceptance.tolist(), [1, 1, 0, 2])

    def test_same_on_mirror_and_independent_of_labels(self):
        frame = sample()
        x = features(frame)
        mirror = frame.assign(n_short_net=-1e6, n_long_net=1e6, f_volume=4)
        for col in frame.columns.drop("trigger"):
            mirror[col] *= -1
        pd.testing.assert_frame_equal(x, features(mirror), check_exact=True)
        self.assertEqual(features(frame.iloc[:0]).shape, (0, 3))

    def test_reject_grid_or_invalid_clock_and_terms(self):
        for column, value in [
            ("trigger", 82800),
            ("trigger", 2048.5),
            ("f_rule", 0),
            ("f_breadth", np.nan),
            ("f_acceptance", -5),
        ]:
            with self.subTest(column=column), self.assertRaises(ValueError):
                features(sample().assign(**{column: value}))
