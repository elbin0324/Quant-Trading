"""Synthetic V24 sweeps, delayed sales, floor exclusions and pre-funded settlement checks."""

import json
import unittest
from unittest.mock import patch

from tests.test_m21_stats import DAYS, HAS_RESEARCH, daily

if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m24_stats as audit


def inputs():
    reviews, actions = [], []
    for lag, cost in audit.COST.items():
        for i, date in enumerate(DAYS):
            key = dict(date=date, s=4500, delay=lag, eligible=i != 1)
            hold = [1000, -500, 500, 0, 250][i] - cost
            early = [0, -500, 1000, 125, 0][i] - cost
            y = (hold - early) / 100 if i != 1 else np.nan
            reviews.append(
                dict(
                    **key,
                    d=1,
                    r=12,
                    review_s=4560 if i != 1 else np.nan,
                    hold_net=hold,
                    flat_net=early,
                    gain=y,
                )
            )
            forecast = [1, np.nan, 0, -3, 1][i]
            actions.append(
                dict(
                    **key,
                    predicted_gain=forecast,
                    prior_gain=1 if i != 1 else np.nan,
                    flatten=int(forecast <= 0),
                )
            )
    result = [pd.DataFrame(reviews), pd.DataFrame(actions)]
    ledgers, books = [], []
    for name in audit.BOOKS:
        rows = []
        book = daily()
        base = book.policy.isin(["base_static", "base_dynamic"])
        book.loc[base, ["n", "net_cents"]] = 0
        book.loc[book.policy.eq("base_static"), "matched_dynamic_cents"] = 0
        for pos, (row, act) in enumerate(zip(reviews, actions, strict=True)):
            date, lag = row["date"], row["delay"]
            payout = row[
                "flat_net"
                if name == audit.FLAT or name == audit.PRIMARY and act["flatten"]
                else "hold_net"
            ]
            # The candidate closes earlier and later places an order absent from the hold account.
            status = "sent"
            if name == audit.HOLD and pos % 5 == 3:
                status = "occupied"
            if name == audit.ORIGINAL and pos == 4:
                status = "floor"
            sent = status == "sent"
            rows.append(
                dict(
                    policy="full_dynamic",
                    date=date,
                    s=4500,
                    scenario=lag,
                    status=status,
                    side=1,
                    qty=int(sent),
                    net_cents=payout if sent else np.nan,
                )
            )
            book.loc[
                book.policy.isin(["full_trail", "full_dynamic"])
                & book.scenario.eq(lag)
                & book.date.eq(date),
                ["n", "net_cents"],
            ] = [int(sent), payout if sent else 0]
        ledgers.append(pd.DataFrame(rows))
        books.append(book)
    return [*books, *result, *ledgers]


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SweepComparisons(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(audit.shared, "DRAWS", 100))

    def test_earlier_fills_and_released_capacity(self):
        args = inputs()
        args[5] = args[5].iloc[::-1]
        result = audit.stats(DAYS, *args)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["seed"], 24024)
        self.assertNotIn("full_trail", result["books"])
        self.assertNotIn("base_dynamic", result["books"])
        primary = result["primary"]["comparisons"]
        self.assertEqual(set(primary), set(audit.CONTROLS))
        self.assertAlmostEqual(
            primary["cash"]["6"]["net"], (1000 - 500 + 1000 + 125 + 250 - 5 * 372) / 100
        )
        self.assertAlmostEqual(primary[audit.HOLD]["6"]["net"], 5 + (125 - 372) / 100)
        fixed = result["frozen_hold"]["6"]
        self.assertEqual(fixed["n"], 4)
        self.assertEqual(fixed["eligible"], 3)
        self.assertEqual(fixed["flatten"], 1)
        self.assertAlmostEqual(fixed["net"], 5)
        self.assertAlmostEqual(fixed["rerouting_net"], -2.47)
        self.assertEqual(result["pre_floor"]["6"]["dates"], 4)
        self.assertEqual(result["pre_floor"]["6"]["cutoff_exclusive"], DAYS[-1])
        self.assertEqual(result["pre_floor"]["12"]["dates"], 5)
        self.assertEqual(result["books"][audit.PRIMARY]["6"]["flatten"], 2)
        self.assertEqual(result["books"][audit.PRIMARY]["6"]["eligible"], 4)
        self.assertAlmostEqual(
            result["books"][audit.PRIMARY]["6"]["recent_daily"], (1000 + 125 + 250 - 3 * 372) / 300
        )

    def test_denominators_and_paired_targets(self):
        result = audit.stats(DAYS, *inputs())
        sweeps = result["sweeps"]["6"]["all"]
        self.assertEqual(sweeps["n"], 5)
        self.assertEqual(sweeps["reviewed_pairs"], 4)
        self.assertEqual(sweeps["flattened_pairs"], 2)
        self.assertAlmostEqual(sweeps["versus_hold"], 6.25 / 5)
        self.assertAlmostEqual(sweeps["review_versus_hold"], 6.25 / 4)
        self.assertAlmostEqual(sweeps["saved_by_flattening"], 6.25)
        self.assertAlmostEqual(sweeps["versus_flat"], 12.5 / 5)
        forecast = result["forecast"]["6"]["all"]
        self.assertEqual(forecast["paired"], 4)
        self.assertAlmostEqual(forecast["realized_on_flatten"], -6.25 / 2)
        self.assertAlmostEqual(forecast["mse"], (9**2 + 5**2 + 1.75**2 + 1.5**2) / 4)
        self.assertAlmostEqual(forecast["normalized_mse"], forecast["mse"] / 225)
        self.assertAlmostEqual(forecast["zero_mse"], (10**2 + 5**2 + 1.25**2 + 2.5**2) / 4)

    def test_no_fit_defaults_to_continuation(self):
        reviews, actions = inputs()[4:6]
        panel = audit._panel(
            DAYS, reviews, actions.assign(predicted_gain=np.nan, prior_gain=np.nan, flatten=0)
        )
        self.assertIsNone(audit._forecast(panel)["mse"])
        self.assertEqual(audit._forecast(panel)["without_forecast"], 8)
        self.assertEqual(audit._economics(panel)["versus_hold"], 0)

    def test_missing_original_blocks_bands(self):
        args = inputs()
        original, ledger = args[3], args[-1]
        missing = (
            original.policy.isin(["full_trail", "full_dynamic"])
            & original.date.eq(DAYS[-1])
            & original.scenario.eq(12)
        )
        original.loc[missing, ["n", "net_cents"]] = pd.NA
        ledger.loc[ledger.date.eq(DAYS[-1]) & ledger.scenario.eq(12), "net_cents"] = np.nan
        result = audit.stats(DAYS, *args)
        self.assertFalse(result["primary"]["available"])
        self.assertIsNone(result["primary"]["comparisons"]["cash"]["6"]["simultaneous_lower"])
        self.assertFalse(result["pre_floor"]["12"]["available"])
        self.assertTrue(result["frozen_hold"]["12"]["available"])

    def test_omitted_passes_and_impossible_trades_fail(self):
        args = inputs()
        reviews, actions = args[4:6]
        for rev, act in [
            (reviews.iloc[1:], actions),
            (reviews.assign(gain=1), actions),
            (reviews.assign(review_s=4570), actions),
            (reviews.assign(hold_net=0), actions),
            (reviews, actions.assign(flatten=1)),
            (reviews, actions.assign(predicted_gain=0)),
            (reviews, actions.assign(prior_gain=0)),
        ]:
            with self.assertRaises(ValueError):
                audit._panel(DAYS, rev, act)
        args[6].loc[0, "net_cents"] += 1
        with self.assertRaises(ValueError):
            audit.stats(DAYS, *args)
