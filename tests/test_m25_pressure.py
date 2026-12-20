"""Synthetic covariance, dated panel and price-only closing pressure comparisons."""

import json
import unittest
from importlib.util import find_spec
from math import pi, sqrt

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m25_pressure import audit


def sample():
    events, paths = [], []
    for month in ("2021-01", "2021-02", "2022-01", "2022-02"):
        for d in (-1, 1):
            key = dict(date=month + ("-04" if d < 0 else "-05"), s=77380)
            mark = 10000 + d * 100
            events.append(
                dict(**key, mark=mark, prev_mark=10000, open_mark=10000 + 50 * d, d=d, open_side=d)
            )
            for side in (-1, 1):
                for delay in (6, 12):
                    # Both fractional returns are exactly +1% or -1%.
                    paths.append(
                        dict(
                            **key,
                            side=side,
                            delay=delay,
                            endpoint_s=79180,
                            endpoint=mark + d * mark // 100,
                        )
                    )
    return pd.DataFrame(events), pd.DataFrame(paths)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Pressure(unittest.TestCase):
    def test_sign_covariance_decomposition_and_illustrative_cost_scale(self):
        e, p = sample()
        report = audit(e, p)
        json.dumps(report, allow_nan=False)
        b = report["overall"]
        self.assertEqual((b["paired"], b["nonzero"], b["correct"]), (8, 8, 8))
        for name in ["ic", "rank_ic", "adjusted_r2"]:
            self.assertAlmostEqual(b[name], 1)
        self.assertAlmostEqual(b["overnight_component"], 0.5)
        self.assertAlmostEqual(b["cash_component"], 0.5)
        self.assertAlmostEqual(b["signed_bp"], 100)
        self.assertAlmostEqual(b["sd_points"], 25)
        self.assertEqual(report["annual"]["2021"]["decisions"], 4)
        self.assertEqual(report["alignment"]["agree"]["decisions"], 8)
        self.assertAlmostEqual(report["bootstrap"]["lower"], 1)
        self.assertAlmostEqual(report["bootstrap"]["upper"], 1)
        self.assertAlmostEqual(report["prior"]["gross_points"], 25 * sqrt(0.0328 * 2 / pi))
        for k, cost in [("6", 3.72), ("12", 6.22)]:
            prior = report["prior"][k]
            self.assertAlmostEqual(prior["required_sd_points"] * 5 * sqrt(0.0328 * 2 / pi), cost)
            self.assertAlmostEqual(prior["required_rho"] * 5 * 25 * sqrt(2 / pi), cost)
        self.assertEqual(report, audit(e[::-1], p.sample(frac=1, random_state=5)))

    def test_ties_disagreement_and_censored_prices(self):
        e, p = sample()
        e.loc[0, ["prev_mark", "d"]] = [9900, 0]
        e.loc[1, "open_mark"] = 9950
        e.loc[2, "open_mark"] = 9900
        e.loc[2, "open_side"] = 0
        p.loc[p.date.eq(e.date[3]), ["endpoint_s", "endpoint"]] = np.nan
        report = audit(e, p)
        a = report["overall"]
        self.assertEqual((a["decisions"], a["paired"], a["missing"], a["nonzero"]), (8, 7, 1, 6))
        self.assertEqual(report["alignment"]["oppose"]["decisions"], 2)
        self.assertEqual(report["alignment"]["flat"]["decisions"], 1)
        self.assertAlmostEqual(a["overnight_component"] + a["cash_component"], a["ic"])
        empty = audit(e, p.assign(endpoint_s=np.nan, endpoint=np.nan))
        self.assertEqual(empty["overall"]["paired"], 0)
        self.assertIsNone(empty["overall"]["ic"])
        self.assertIsNone(empty["bootstrap"]["lower"])
        self.assertIsNone(empty["prior"]["6"]["required_rho"])
        json.dumps(empty, allow_nan=False)

    def test_reject_multiple_endpoints_and_unmatched_keys(self):
        e, p = sample()
        with self.assertRaises(ValueError):
            audit(e, p.iloc[1:])
        with self.assertRaises(ValueError):
            audit(e.assign(d=-e.d), p)
        with self.assertRaises(ValueError):
            audit(e, p.assign(endpoint_s=79179))
        with self.assertRaises(ValueError):
            audit(e, p.assign(endpoint_s=79190))
        with self.assertRaises(ValueError):
            audit(e, p.assign(endpoint_s=np.nan))
        with self.assertRaises(ValueError):
            audit(e, p.assign(date=p.date.where(p.index != 0, "2021-01-07")))
        p.loc[1, "endpoint"] += 1
        with self.assertRaises(ValueError):
            audit(e, p)
