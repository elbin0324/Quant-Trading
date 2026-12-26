import unittest

import numpy as np
import pandas as pd

from quant import m14_learn as learner
from quant import m14_options as opt


def sample():
    days = pd.to_datetime(["2023-04-20", "2023-04-21", "2023-04-24", "2023-04-25", "2023-04-26"])
    prices = pd.DataFrame(
        [[20, 18, 21, 100, 135, 9]] * 5, index=days, columns=opt.INDICES, dtype=float
    )
    return days, prices


class OptionsTest(unittest.TestCase):
    def test_two_day_lag_and_no_prelaunch_vix1d(self):
        days, prices = sample()
        a = opt.calendar(days[-3:], days, prices)
        self.assertEqual(a["asof"].tolist(), ["2023-04-21", "2023-04-21", "2023-04-24"])
        self.assertEqual(a.has_one.tolist(), [False, False, True])
        self.assertEqual(a.one_day.tolist()[:2], [0, 0])
        self.assertAlmostEqual(a.one_day.iloc[-1], np.log(0.5) / 0.4)
        prices.iloc[-2:] = 999
        pd.testing.assert_frame_equal(opt.calendar(days[-3:], days, prices), a)

    def test_no_forward_fill_and_sign(self):
        days, prices = sample()
        prices.loc[days[2], "SKEW"] = np.nan
        a = opt.calendar(days[-3:], days, prices)
        x = pd.DataFrame(
            {"date": ["2023-04-26"] * 2, "f_rule": [1, -1], "f_hour": [10, 0]}, index=[6, 1]
        )
        z = opt.options(x, a)
        self.assertEqual(z.index.tolist(), [6, 1])
        self.assertEqual(a.available.iloc[-1], 5)
        self.assertEqual(z["skew"].tolist(), [0, 0])
        self.assertEqual(z.reaction_stress.iloc[0], -z.reaction_stress.iloc[1])
        self.assertEqual(z.trend_stress.iloc[0], -4)
        with self.assertRaises(ValueError):
            opt.options(x, a.assign(asof="2023-04-25"))

    def test_no_lookahead_on_extreme_future_payoffs(self):
        days, prices = sample()
        z = opt.calendar(days[-3:], days, prices)
        raw = {k: 0.0 for k in learner.TRAIN}
        seed = pd.DataFrame(
            [
                dict(
                    raw,
                    date="2022-01-05",
                    s=0,
                    d=1,
                    stage=1,
                    trigger=55,
                    f_attack=1,
                    pts=8,
                    n_long_net=5,
                    n_short_net=-5,
                )
            ]
        )
        v = seed.assign(date="2023-04-26")
        base = learner.fit_predict(seed, v, year=2023)[0]
        events = v.assign(signed_r=base.signed_r)
        lagged = pd.concat([z, z.iloc[[0]].assign(date="2022-01-05", asof="2022-01-03")])
        pred, fit = opt.extended(seed, events, lagged)
        future = events.assign(n_long_net=1e9, n_short_net=-1e9)
        other, record = opt.extended(seed, future, lagged)
        pd.testing.assert_series_equal(pred, other)
        self.assertEqual(fit, record)

    def test_refuse_stale_and_ambiguous(self):
        days, p = sample()
        with self.assertRaises(ValueError):
            opt.calendar(["2023-05-06"], days, p)
        with self.assertRaises(ValueError):
            opt.calendar(days[-3:], days, pd.concat([p, p]))
        with self.assertRaises(ValueError):
            opt.calendar(days[-3:], days, p.assign(VIX=0))
