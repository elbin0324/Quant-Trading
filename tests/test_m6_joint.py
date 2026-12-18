"""Chronology and reference-solve checks for the trigger-time joint fit."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "threadpoolctl"))

if RESEARCH:
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits

    from quant import m6_joint as m


DAY = "2021-01-01"


def sample():
    rng = np.random.default_rng(603)
    n = 720
    features = [*m.CONTEXT, *m.REACTION]
    a = pd.DataFrame(rng.normal(size=(n, len(features))), columns=features)
    a["date"] = np.repeat(["2020-01-09", "2020-11-24", DAY, "2021-04-07"], [300, 360, 30, 30])
    a["plan"] = np.tile(m.PLANS, n // len(m.PLANS))
    a["gross"] = rng.normal(size=n)
    a["y"] = 20 * a.r_move * a.x_strength + 10 * a.r_pressure - 4
    a.loc[0, "y"] = np.nan
    a.loc[1, "r_move"] = 100
    return a.sample(frac=1, random_state=661)


def reference(frame):
    """Independent, explicit least squares on the expanded plan interactions."""
    a = frame[(frame.date >= DAY) | frame.y.notna()].reset_index(drop=True)
    h = (a.date < DAY).to_numpy()
    w = np.exp2((a.date.to_numpy("datetime64[D]")[h] - np.datetime64(DAY)).astype(int) / 730)
    r = a[[*m.REACTION, *m.CONTEXT]].to_numpy()
    mu = np.average(r[h], axis=0, weights=w)
    sd = np.sqrt(np.average((r[h] - mu) ** 2, axis=0, weights=w))
    z = np.clip((r - mu) / np.maximum(sd, 1e-8), -4, 4)
    design = np.column_stack([z, *(z[:, i] * z[:, j] for i in range(3) for j in range(3, 7))])
    k = design.shape[1]
    full = np.zeros((len(a), k * 7))
    baseline = np.zeros(len(a))
    orientation = np.where(a.plan.isin(["break", "retest"]), 1.0, -1.0)
    for j, plan in enumerate(m.PLANS, 1):
        use = (a.plan == plan).to_numpy()
        center = np.average(design[use & h], axis=0, weights=w[use[h]])
        full[use, :k] = full[use, j * k : (j + 1) * k] = design[use] - center
        baseline[use] = np.average(a.y[use & h], weights=w[use[h]])
    y = (a.y.to_numpy() - baseline) * orientation
    penalty = np.diag(np.sqrt(np.repeat([12000] + [36000] * 6, k)))
    matrix = np.vstack((full[h] * np.sqrt(w[:, None]), penalty))
    rhs = np.r_[y[h] * np.sqrt(w), np.zeros(len(penalty))]
    beta = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
    return baseline[~h] + 0.5 * orientation[~h] * (full[~h] @ beta)


@unittest.skipUnless(RESEARCH, "requires research extra")
class TriggerFit(unittest.TestCase):
    def test_block_solve_agrees_with_full_penalized_regression(self):
        a = sample()
        with threadpool_limits(limits=1):
            np.testing.assert_allclose(m.forecast(a, DAY), reference(a), atol=1e-11, rtol=0)

    def test_future_perturbation_and_missing_outcomes(self):
        a = sample()
        future = a.date >= DAY
        result = m.forecast(a, DAY)
        self.assertEqual(result.shape, (int(future.sum()),))
        # Any accidental conversion of future labels to doubles would now fail.
        a["y"] = a.y.astype(object)
        a.loc[future, "y"] = "unobserved"
        a["gross"] *= -500
        np.testing.assert_array_equal(m.forecast(a, DAY), result)
        a.loc[future, "y"] = np.nan
        np.testing.assert_array_equal(m.forecast(a, DAY), result)
        # Keep one test contact unchanged. Other test features cannot shift it.
        others = a.index[future][1:]
        a.loc[others, ["r_move", "x_strength"]] = 1e6
        self.assertAlmostEqual(m.forecast(a, DAY)[0], result[0])
        a.loc[0, "x_strength"] = np.nan
        self.assertAlmostEqual(m.forecast(a, DAY)[0], result[0])

    def test_predictions_follow_original_order_even_with_duplicate_index(self):
        a = sample()
        original = pd.Series(m.forecast(a, DAY), index=a.index[a.date >= DAY])
        b = a.sample(frac=1, random_state=12)
        wanted = original.loc[b.index[b.date >= DAY]].to_numpy()
        b.index = np.zeros(len(b), dtype=int)
        np.testing.assert_allclose(m.forecast(b, DAY), wanted, atol=1e-11, rtol=0)

    def test_signed_sharing_and_calendar_weighted_means(self):
        a = pd.DataFrame(
            dict(
                date=["2020-01-01"] * 4 + [DAY] * 2,
                plan=["touch", "touch", "break", "break", "touch", "break"],
                x_signal=[-1, 1, -1, 1, 1, 1],
                y=[0, 0, -20, 20, np.nan, np.nan],
            )
        )
        fade, follow = m.forecast(a, DAY)
        self.assertLess(fade, 0)
        self.assertGreater(follow, -fade)
        a["x_signal"] = 1
        a.loc[0, ["date", "y"]] = ["2018-01-01", -30]
        np.testing.assert_allclose(m.forecast(a, DAY), [-10, 0], atol=1e-12)

    def test_missing_history_or_invalid_features_fail(self):
        a = sample()
        for bad in (
            a[a.date >= DAY],
            a.assign(r_move=np.inf),
            a.assign(y=np.inf),
            a.assign(plan="unknown"),
        ):
            with self.assertRaises(ValueError):
                m.forecast(bad, DAY)
