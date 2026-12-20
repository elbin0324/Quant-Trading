"""Cross-market proxy arithmetic, classification uncertainty and wall-clock checks."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m26_pressure import audit


def sample():
    events, paths = [], []
    for day in ("2021-03-10", "2021-03-16", "2021-11-02", "2021-11-10"):
        d = int(day in ("2021-03-10", "2021-11-02"))
        sign = 2 * d - 1
        key = dict(date=day, s=27007)
        events.append(
            dict(
                **key,
                mark=20000,
                prev_mark=20000 - sign * 50,
                open_mark=20000,
                r=93,
                d=d,
                open_side=d,
                nq_volume=100,
                nq_buy=50 - 25 * sign,
                nq_sell=50 + 25 * sign,
                nq_delta=-50 * sign,
                nq_minutes=60,
                nq_estimated=0,
            )
        )
        for side in (1, -1):
            for delay in (6, 12):
                paths.append(
                    dict(
                        **key, side=side, delay=delay, endpoint_s=34209, endpoint=20000 + 20 * sign
                    )
                )
    return pd.DataFrame(events), pd.DataFrame(paths)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Pressure(unittest.TestCase):
    def test_signed_volume_and_clock_alignment(self):
        e, p = sample()
        report = audit(e[::-1], p.sample(frac=1, random_state=4))
        json.dumps(report, allow_nan=False)
        a = report["overall"]
        self.assertEqual(report["bootstrap"]["seed"], 26026)
        self.assertEqual(a["negative_delta"], 2)
        self.assertEqual(a["same_sign"], 4)
        self.assertAlmostEqual(a["classified_share"], 1)
        self.assertAlmostEqual(a["signal_ic"], 1)
        self.assertAlmostEqual(a["ic"], 1)
        self.assertAlmostEqual(a["price_ic"], 1)
        self.assertAlmostEqual(a["difference_bp"], 20)
        self.assertAlmostEqual(a["selected_bp"], 10)
        self.assertEqual(a["risk"]["6"]["fits_120"], 2)
        self.assertEqual(a["risk"]["12"]["fits_120"], 0)
        self.assertEqual(a["risk"]["12"]["fits_240"], 2)
        self.assertEqual(report["london_0800_et"]["03:00"]["decisions"], 2)
        self.assertEqual(report["london_0800_et"]["04:00"]["decisions"], 2)

    def test_residual_classification_does_not_select_a_new_rule(self):
        e, p = sample()
        cols = ["nq_buy", "nq_sell", "nq_delta"]
        # Delta -2 can become zero, but +2 can reach only zero, not a buy.
        e.loc[0, cols] = [48, 50, -2]
        e.loc[1, cols] = [50, 48, 2]
        e.loc[3, cols] = [48, 48, 0]
        p.loc[p.date.eq(e.date[0]), ["endpoint", "endpoint_s"]] = np.nan
        a = audit(e, p)["overall"]
        self.assertEqual((a["incomplete"], a["ambiguous"], a["ambiguous_selected"]), (3, 2, 1))
        self.assertEqual((a["negative_delta"], a["zero_delta"]), (2, 1))
        self.assertEqual((a["paired"], a["selected_pairs"]), (3, 1))
        self.assertEqual(a["risk"]["6"]["fits_120"], 2)

    def test_missing_endpoints_and_invalid_classifications(self):
        e, p = sample()
        empty = audit(e, p.assign(endpoint=np.nan, endpoint_s=np.nan))
        json.dumps(empty, allow_nan=False)
        self.assertIsNone(empty["overall"]["ic"])
        self.assertIsNone(empty["overall"]["selected_bp"])
        self.assertEqual(empty["overall"]["missing"], 4)
        for change in [
            dict(nq_estimated=1),
            dict(nq_minutes=59),
            dict(nq_volume=90),
            dict(nq_delta=-e.nq_delta),
            dict(d=1),
            dict(open_side=0),
        ]:
            with self.assertRaises(ValueError):
                audit(e.assign(**change), p)
        with self.assertRaises(ValueError):
            audit(e, p.assign(endpoint_s=28807))
