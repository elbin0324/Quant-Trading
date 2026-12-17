import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m4_hypothesis import score
    from quant.m4_market import CASH, features


def proposal(**changes):
    return (
        dict(
            s=57600,
            family="reject",
            plan="clock",
            x_strength=4,
            x_market_opening_seen=1,
            x_market_opening_rel=0.5,
            x_market_prior_daily_available=1,
            x_market_inside_value=0,
            x_market_value_distance=1,
        )
        | changes
    )


@unittest.skipUnless(RESEARCH, "research extra")
class OpeningDrive(unittest.TestCase):
    def test_cutoffs_and_unavailable_context(self):
        excluded = [
            proposal(s=57599),
            proposal(s=75600),
            proposal(family="break"),
            proposal(family="retest"),
            proposal(family="magnet"),
            proposal(x_strength=3.5),
            proposal(x_market_opening_seen=0),
            proposal(x_market_opening_rel=0.499),
            proposal(x_market_opening_rel=-1),
            proposal(x_market_prior_daily_available=0),
            proposal(x_market_inside_value=1),
            proposal(x_market_value_distance=-1),
            proposal(x_market_value_distance=np.nan),
        ]
        panel = pd.DataFrame([proposal(), proposal(s=75599), *excluded])
        np.testing.assert_array_equal(score(panel), [1, 1] + [0] * len(excluded))

    def test_only_clock_and_no_dependence_on_labels_or_other_rows(self):
        panel = pd.DataFrame(
            [proposal(plan=k) for k in ("clock", "runner", "scalp", "structure")],
            index=[8, 8, 1, 1],
        )
        flags = score(panel)
        self.assertEqual(flags.dtype, float)
        np.testing.assert_array_equal(flags, [1, 0, 0, 0])
        panel["net"] = [-1e6, 1e6, 0, np.nan]
        np.testing.assert_array_equal(score(panel), flags)
        np.testing.assert_array_equal(score(panel.iloc[:1]), flags[:1])
        self.assertEqual(score(panel.iloc[:0]).shape, (0,))

    def test_signed_market_features_and_frozen_opening_range(self):
        prior = dict(
            prev=dict(profile=(5000, 4995, 5005), close=5000, proxy=0),
            closes=np.full(21, 5000.0),
        )
        for d in (-1, 1):
            # Ten points net on a twenty-point opening range, then a new
            # extreme which must not enter that denominator.
            t = CASH + np.arange(0, 1861, 3)
            p = np.full(len(t), 5000.0)
            p[[300, 600, 610, -1]] += d * np.array([20, 10, 50, 6])
            tape = np.column_stack((t, p))
            event = dict(s=t[-1], i=len(t) - 1, side=d, mark=p[-1], atr=2, start=0)
            rows = []
            for side in (d, -d):
                x = features(tape, event | dict(side=side), prior, None, "2024-01-04", {}, {})
                rows.append(proposal(s=t[-1], **{"x_" + k: v for k, v in x.items()}))
            np.testing.assert_array_equal(score(pd.DataFrame(rows)), [1, 0])
