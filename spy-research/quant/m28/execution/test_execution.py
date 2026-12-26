"""Synthetic paths and cash ledger invariants. No historical prices required."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from . import Config, expected_cost, matched, paired_labels, simulate


def market(n=1, price=100.0):
    return {
        "dates": np.arange(n) + 20190101,
        "bars": np.full((n, 390, 5), float(price)),
        "valid": np.ones((n, 390), bool),
    }


def order(day=0, t=0, side=1, risk=1.0, **settings):
    return dict(day=day, t=t, side=side, risk=risk, **settings)


def tape(end=900, start=0):
    sec = np.arange(start, end, 3, dtype=np.int32)
    return {
        "sec": sec,
        "price": np.where(np.arange(len(sec)) % 2, 100.01, 100.0),
        "offset": np.array([0, len(sec)], dtype=np.int64),
    }


class PriceRules(unittest.TestCase):
    def test_timing_cash_and_no_overlap(self):
        d = market()
        d["bars"][0, 1, :4] = 106.0  # the embargo minute cannot supply the fill
        d["bars"][0, 4, :4] = 101.0
        a = simulate(
            d,
            [
                order(t=4, hold=2),
                order(t=2, hold=2),
                order(t=0, hold=2),
                order(t=1, hold=2),
            ],
        )
        self.assertEqual(a.decisions.order_id.tolist(), [2, 3, 1, 0])
        self.assertEqual(a.decisions.status.tolist(), ["filled", "busy", "busy", "filled"])
        self.assertTrue(a.decisions.loc[1:2, "cash_before"].isna().all())
        t = a.trades.iloc[0]
        self.assertEqual((t.entry_t, t.entry, t.exit_t), (2, 100.0, 4))
        self.assertAlmostEqual(t.gross, t.qty)
        self.assertAlmostEqual(a.decisions.cash_before.iloc[3], 30000 + t.net)
        self.assertAlmostEqual(a.fills.net.sum(), a.daily.net.sum())
        self.assertAlmostEqual(a.summary["ending_equity"], 30000 + a.trades.net.sum())

    def test_fixed_fee_and_subcent_rounding(self):
        d = market(price=500.0)
        d["bars"][0, 3, :4] = 500.001
        a = simulate(d, [order(hold=1)])
        t = a.trades.iloc[0]
        self.assertEqual(t.qty, 59)
        self.assertAlmostEqual(t.gross, 0.06)
        self.assertAlmostEqual(t.fees, 2.62)
        self.assertAlmostEqual(t.friction, 1.18)
        self.assertAlmostEqual(t.net, -3.74)
        self.assertAlmostEqual(float(expected_cost(500.0, 1.0)), 3.80 / 59)
        self.assertGreater(float(expected_cost(500.0, 1.0, parts=3)), 3.80 / 59)
        self.assertEqual(float(expected_cost(500.0, 1.0, config=Config(slip=0.0, fee="none"))), 0.0)

    def test_gap_labels_and_cutoff(self):
        d = market(3)
        d["bars"][:, 3, :4] = (100.0, 101.0, 99.9, 100.0)
        d["bars"][:, 4, :4] = 97.0
        d["valid"][1, 4] = False
        d["valid"][2, 1] = False
        y = paired_labels(d, [0, 386, 387], 1.0, 45)
        self.assertEqual((y["long"][0, 0], y["long_end"][0, 0]), (-3.0, 4))
        self.assertEqual((y["short"][0, 0], y["short_end"][0, 0]), (-1.0, 3))
        self.assertTrue(np.isnan(y["long"][1, 0]))
        self.assertEqual(y["short"][1, 0], -1.0)
        self.assertTrue(np.isnan(y["entry"][2]).all())
        self.assertEqual(y["long_end"][0, 1], 389)
        self.assertTrue(np.isnan(y["entry"][:, 2]).all())
        last = simulate(d, [order(t=386), order(day=1, t=387)])
        self.assertEqual(last.trades.iloc[0].reason, "cutoff")
        self.assertEqual(simulate(market(), [order(t=387)]).decisions.status.item(), "too_late")

    def test_stop_first_and_target_first(self):
        for side in (1, -1):
            d = market()
            d["bars"][0, 2, :4] = (100.0, 101.1, 98.9, 100.0)
            orders = [order(first=1.0, side=side)]
            pessimistic = simulate(d, orders).trades.iloc[0]
            optimistic = simulate(d, orders, Config(mode="target_first")).trades.iloc[0]
            self.assertEqual((pessimistic.ambiguous, pessimistic.wicks), (1, 1))
            self.assertEqual(pessimistic.gross, -pessimistic.qty)
            self.assertEqual(optimistic.gross, optimistic.qty)
            self.assertEqual(optimistic.reason, "target1")
            self.assertEqual(
                simulate(d, orders, Config(mode="close_only")).trades.reason.item(),
                "timeout",
            )

    def test_trade_through_and_open_priority(self):
        d = market()
        d["bars"][0, 2, 1] = 101.0  # mere touch
        d["bars"][0, 3, :4] = (101.25, 101.50, 98.50, 100.0)
        a = simulate(d, [order(parts=2, first=1.0)])
        self.assertEqual(a.fills.reason.tolist(), ["entry", "target1", "stop"])
        self.assertEqual(a.fills.minute.tolist(), [2, 3, 3])
        self.assertEqual(a.fills.reference.tolist(), [100.0, 101.0, 99.0])
        self.assertEqual(a.trades.ambiguous.item(), 0)

    def test_three_parts_then_a_delayed_stop(self):
        d = market()
        d["bars"][0, 2, :4] = (100.0, 102.1, 99.8, 102.0)
        d["bars"][0, 3, :4] = (102.0, 102.0, 100.1, 101.0)
        d["bars"][0, 4, :4] = 100.4
        r = simulate(d, [order(parts=3, first=1.0, second=2.0, trail=1.0)])
        self.assertEqual(r.fills.reason.tolist(), ["entry", "target1", "target2", "trail"])
        self.assertEqual(r.fills.minute.tolist(), [2, 2, 2, 4])
        self.assertAlmostEqual(r.fills.reference.iloc[-1], 100.4)
        self.assertAlmostEqual(r.fills.stop.iloc[-1], 101.0)
        self.assertEqual(r.stops.requested_t.tolist(), [2])
        self.assertEqual(r.stops.effective_t.tolist(), [4])
        self.assertEqual(r.fills.qty.iloc[0], r.fills.qty.iloc[1:].sum())
        self.assertAlmostEqual(r.fills.net.sum(), r.trades.net.item())

    def test_close_only_exit_embargo(self):
        d = market()
        d["bars"][0, 3, :4] = 98.0
        d["bars"][0, 4, :4] = 99.0
        d["bars"][0, 5, :4] = 97.0
        a = simulate(d, [order()], Config(mode="close_only"))
        self.assertEqual((a.trades.exit_t.item(), a.fills.reference.iloc[-1]), (5, 97.0))

    def test_review_timing_and_original_stop(self):
        d = market(3)
        d["bars"][1, 46, :4] = 98.0
        d["bars"][2, 15, :4] = 98.0
        orders = [order(day=i, hold=90, review_exit=True) for i in range(3)]
        r = simulate(d, orders)
        self.assertEqual(r.trades.exit_t.tolist(), [47, 46, 15])
        self.assertEqual(r.trades.reason.tolist(), ["review", "stop", "stop"])
        self.assertEqual(r.trades.review_event.iloc[:2].tolist(), [1.0, 1.0])
        self.assertTrue(np.isnan(r.trades.review_event.iloc[2]))
        self.assertNotIn("review_exit", r.decisions)
        # Changing a future review cannot alter admission, reserve or size.
        later = simulate(d, [dict(x, review_exit=False) for x in orders])
        pd.testing.assert_frame_equal(
            r.trades.iloc[:1][["qty", "reserve", "entry"]],
            later.trades.iloc[:1][["qty", "reserve", "entry"]],
        )

    def test_control_amendments_and_exit(self):
        d = market(2)
        levels = np.zeros((2, 390))
        levels[0, 2:4] = [99.85, 99.5]  # second amendment would loosen
        d["bars"][0, 5, 2] = 99.8
        trim, full = np.zeros((2, 390), bool), np.zeros((2, 390), bool)
        trim[1, [2, 3, 5]] = True
        full[1, 5] = True
        controls = {"stop_long": levels, "trim_short": trim, "exit_short": full}
        a = simulate(d, [order(parts=1), order(day=1, side=-1, parts=3)], controls=controls)
        alternative = matched(d, a.trades, controls=controls)
        np.testing.assert_array_equal(a.trades.net, alternative.paths.net)
        self.assertEqual(a.stops.effective_t.tolist(), [4])
        self.assertEqual(a.trades.reason.tolist(), ["trail", "signal"])
        self.assertEqual(a.fills[a.fills.day == 1].minute.tolist(), [2, 4, 7])

    def test_pending_trim_cannot_sell_an_already_closed_slice(self):
        d = market()
        d["bars"][0, 3, 1] = 101.1
        control = np.zeros((1, 390), bool)
        control[0, 2] = True
        r = simulate(d, [order(parts=3, first=1.0)], controls={"trim_long": control})
        self.assertEqual(r.fills.reason.tolist(), ["entry", "target1", "timeout"])


class RiskAndIntegrity(unittest.TestCase):
    def test_interruption_and_preentry_cancel(self):
        d = market(3)
        d["valid"][0, 3:7] = False
        d["bars"][0, 7, :4] = 98.5
        d["valid"][1, 1] = False
        d["bars"][2, 3, 1] = np.nan
        a = simulate(d, [order(), order(t=10), order(day=1), order(day=2)])
        self.assertEqual(a.decisions.status.tolist(), ["filled", "missing", "cancel_gap", "filled"])
        self.assertEqual(a.trades.exit_t.tolist(), [7, 4])
        self.assertEqual(a.trades.reason.tolist(), ["gap", "gap"])
        self.assertEqual(a.fills.reference.iloc[1], 98.5)

    def test_unresolved_gap_persists_across_days(self):
        d = market(2)
        d["valid"][0, 5:] = False
        a = simulate(d, [order(), order(day=1)])
        self.assertEqual(a.decisions.status.tolist(), ["unresolved", "frozen"])
        self.assertIsNone(a.summary["net"])
        self.assertTrue(a.daily.equity.isna().all())
        self.assertEqual(a.fills.reason.tolist(), ["entry"])

    def test_budget_floor_and_daily_resets(self):
        d = market(2)
        d["bars"][0, 3, :4] = 95.0
        orders = [order(), order(t=5), order(day=1)]
        a = simulate(d, orders)
        self.assertEqual(a.decisions.status.tolist(), ["filled", "daily_halt", "filled"])
        self.assertEqual(a.trades.over_risk.iloc[0], 1)
        b = simulate(d, orders, Config(floor=29700.0))
        self.assertEqual(b.decisions.status.tolist(), ["filled", "floor", "floor"])
        d["bars"][0, 3, :4] = 99.0
        c = simulate(d, orders, Config(daily_risk=100.0))
        self.assertLess(c.trades.qty.iloc[1], c.trades.qty.iloc[0])
        self.assertLessEqual(c.trades.reserve.iloc[1], 100 + c.trades.net.iloc[0] + 1e-7)
        self.assertEqual(c.trades.qty.iloc[2], c.trades.qty.iloc[0])

    def test_no_repricing_and_separate_caps(self):
        d = market(2)
        first = [order(day=0, risk=0.05), order(day=1, risk=0.05, side=-1)]
        ref = simulate(d, first)
        d["bars"][:, 2, :4] = 103.0
        a = simulate(d, first)
        self.assertEqual(a.decisions.status.tolist(), ["excess_gross", "excess_gross"])
        self.assertEqual(a.decisions.qty.tolist(), ref.decisions.qty.tolist())
        b = simulate(market(), [order(risk=0.05, notional_weight=0.5)])
        self.assertLess(b.trades.qty.item() * 100, 15000.0)
        c = simulate(market(), [order(notional_weight=0.5)])
        self.assertEqual(c.trades.qty.item(), simulate(market(), [order()]).trades.qty.item())

    def test_matched_positions_and_revision(self):
        d = market()
        r = simulate(d, [order(hold=5), order(t=7, hold=5)])
        same = matched(d, r.trades)
        np.testing.assert_array_equal(r.trades.net, same.paths.net)
        frozen = r.trades.assign(hold=90, review_after=45, review_exit=[True, False])
        alternative = matched(d, frozen)
        self.assertEqual(alternative.paths.exit_t.tolist(), [47, 99])
        self.assertEqual(alternative.paths.qty.tolist(), r.trades.qty.tolist())
        self.assertNotIn("equity", alternative.paths)
        with self.assertRaises(ValueError):
            matched(d, r.trades.assign(entry=3.0))

    def test_random_path_parity(self):
        rng = np.random.default_rng(421)
        d = market(80)
        path = 100.0 + np.cumsum(rng.normal(0.0, 0.08, (80, 390)), axis=1)
        d["bars"][:, :, 0] = path
        d["bars"][:, :, 1] = path + 0.04
        d["bars"][:, :, 2] = path - 0.06
        d["bars"][:, :, 3] = path + 0.01
        for delay in (2, 3):
            y = paired_labels(d, [0], 0.32, 45, delay=delay)
            for side, key in [(1, "long"), (-1, "short")]:
                a = simulate(
                    d,
                    [order(day=i, side=side, risk=0.32) for i in range(80)],
                    Config(delay=delay),
                )
                z = a.trades
                np.testing.assert_allclose(z.gross, y[key][:, 0] * z.qty, atol=0.00500001, rtol=0.0)
                np.testing.assert_array_equal(z.exit_t, y[key + "_end"][:, 0])
                self.assertAlmostEqual(a.summary["net"], a.fills.net.sum())

    def test_reject_bad_input_before_native_code(self):
        d = market()
        for bad in (
            order(day=1),
            order(t=-1),
            order(parts=4),
            order(second=0.1),
            order(side=0),
        ):
            with self.assertRaises(ValueError):
                simulate(d, [bad])
        with self.assertRaises(ValueError):
            simulate(d, [order(), order()])
        self.assertEqual(simulate(d, []).summary["ending_equity"], 30000.0)


class OrderedSamples(unittest.TestCase):
    def test_first_arrival_and_gap_over_stop(self):
        s = tape(start=1)
        s["price"][s["sec"] == 127] = 98.25
        d = market()
        a = simulate(d, [order()], samples=s)
        self.assertEqual(a.fills.second.tolist(), [121, 127])
        self.assertEqual(a.trades.reason.item(), "stop")
        self.assertEqual(a.fills.reference.iloc[-1], 98.25)
        self.assertEqual(a.trades.over_risk.item(), 1)
        self.assertAlmostEqual(
            matched(d, a.trades, samples=s).paths.net.item(), a.trades.net.item()
        )

    def test_interrupted_and_stale_exit(self):
        for stale in (False, True):
            s = tape()
            if stale:
                s["price"][(s["sec"] >= 126) & (s["sec"] < 210)] = 100.2
                expected = 210
            else:
                keep = (s["sec"] < 129) | (s["sec"] >= 144)
                s["sec"], s["price"] = s["sec"][keep], s["price"][keep]
                s["offset"][-1] = keep.sum()
                expected = 144
            a = simulate(market(), [order(), order(t=7)], samples=s)
            self.assertEqual(a.trades.exit_s.item(), expected)
            self.assertEqual(a.trades.reason.item(), "gap")
            self.assertEqual(a.decisions.status.iloc[1], "missing")

    def test_unknown_end_and_empty_tape(self):
        a = simulate(market(), [order()], samples=tape(end=141))
        self.assertFalse(a.summary["resolved"])
        b = simulate(market(), [order()], samples=tape(end=0))
        self.assertEqual(b.decisions.status.item(), "missing")
        self.assertEqual(b.summary["net"], 0.0)


if __name__ == "__main__":
    unittest.main()
