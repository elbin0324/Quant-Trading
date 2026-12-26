"""Synthetic decisions and OHLCV prefixes. No archived prices or fitted models."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant.v1_eval import LABEL, evaluate, expected, paired_interval, simulate, ticket
    from quant.v1_exits import mark_exits
    from quant.v1_panel import GRID, HORIZON, SIDES, Panel, widths

DAY = "2020-01-02"


def flat(n=390):
    return np.tile([100.0, 100, 100, 100, 1000], (n, 1))


def session(bars, risk=0.04):
    t = GRID[GRID <= len(bars)]
    r = np.full(len(t), risk)
    marks = [mark_exits(bars, t[:, None], SIDES, *widths(r), HORIZON, delay=d) for d in (1, 2)]
    empty = np.full((len(t), 1), np.nan)
    audit = {DAY: dict(decisions=len(t), chain=None)}
    return Panel(np.full(len(t), DAY), t, bars[t - 1, 3], r, empty, empty, empty, *marks, [], audit)


@unittest.skipUnless(RESEARCH, "requires the research extra")
class EvaluationTest(unittest.TestCase):
    def test_decision_cost_uses_spot_and_realized_cost_uses_the_sale_once(self):
        bars = flat(43)
        bars[34, :4] = 240.01  # A sale at 240 gives exactly 2.515 in fees.
        bars[41, :4] = 110
        p = session(bars)
        net = expected(p, np.full((len(p.t), 6), 1.5))
        np.testing.assert_allclose(net[0], 6 - 2 - 2.52)
        for action, gross, fees in [(4, 1000, 2.25), (5, -1000, 2.23)]:
            for friction in (0.01, 0.02):
                trade = ticket(p, 0, action, net[0, action], friction=friction)
                self.assertEqual(trade["gross"], gross)
                self.assertEqual(trade["fees"], fees)
                self.assertEqual(trade["impact"], 200 * friction)
                self.assertAlmostEqual(trade["net"], gross - 200 * friction - fees)
                self.assertAlmostEqual(trade["expected"], 1.48)

    def test_inclusive_hurdle_cooldown_attempt_limit_and_forced_clocks(self):
        p = session(flat())
        net = np.zeros((len(p.t), 6))
        net[:, 0] = 1
        net[0, 0] = 0.9999
        daily, trades, missing, n = simulate(p, net)
        self.assertEqual(n, 170)
        self.assertFalse(missing)
        # A 10:07 decision enters at 10:08 and expires at 10:11. Next decision at 10:13.
        self.assertEqual([t["minute"] for t in trades], list(range(37, 85, 6)))
        self.assertEqual(daily[DAY], -33.84)
        _, trades, _, n = simulate(p, net - 10, forced=True)
        self.assertEqual(n, 12)
        self.assertEqual([t["minute"] for t in trades], list(range(35, 275, 30)))
        self.assertEqual(simulate(p, net, flat=True), ({DAY: 0.0}, [], [], 0))

    def test_realized_loss_limit_can_bind_under_stress_without_changing_hurdle(self):
        bars = flat()
        bars[41, :4] = 98.5423
        bars[42, :4] = 98
        p = session(bars)
        net = np.zeros((len(p.t), 6))
        net[[0, 5], 4] = 1
        for kwargs, loss, count in [
            ({}, -149.99, 2),
            (dict(friction=0.02), -151.99, 1),
            (dict(delayed=True), -204.22, 1),
        ]:
            _, trades, _, n = simulate(p, net, **kwargs)
            self.assertEqual(n, 2)
            self.assertEqual(len(trades), count)
            self.assertEqual(trades[0]["net"], loss)
        bars[41, :4] = 98.5422
        daily, trades, _, _ = simulate(session(bars), net)
        self.assertEqual(daily[DAY], -150)
        self.assertEqual(len(trades), 1)

    def test_target_first_reprices_the_same_actions_even_if_loss_limit_would_change(self):
        bars = flat()
        bars[36, 1:3] = [102.11, 98.50]
        p = session(bars, 1.2)
        scores = np.zeros((len(p.t), 4, 6))
        scores[[0, 3], 3, 0] = 0.1
        scores[0, 2, 5] = 0.1
        scores[0, 1, 2] = 0.1
        info, results, _ = evaluate(p, scores)
        for name, action, reason, gross in [
            (LABEL, 0, "stop", -150),
            ("Target first", 0, "target", 210),
            ("Chart only", 5, "time", 0),
            ("Before calibration", 2, "time", 0),
        ]:
            (trade,) = results[name][1]
            self.assertEqual((trade["signal_row"], trade["action"]), (0, action))
            self.assertEqual((trade["reason"], trade["gross"]), (reason, gross))
        self.assertEqual(info["stats"]["ambiguous"], 1)

    def test_matched_exits_preserve_short_side_and_allow_overlapping_positions(self):
        bars = flat(43)
        bars[[36, 40], 2] = 99.92
        bars[41, :4] = 99.98
        bars[42, 2] = 99.87
        p = session(bars)
        scores = np.zeros((len(p.t), 4, 6))
        scores[[0, 2], 3, 1] = 2
        scores[[0, 2], 3, 2] = 1.5  # The independent Runner would choose long.
        info, results, _ = evaluate(p, scores)
        self.assertEqual([r["side"] for r in results["Runner only"][1]], [1, 1])
        quick, runner, timed = info["matched_exits"]
        self.assertEqual((quick["targets"], quick["gross"]), (2, 14))
        self.assertEqual((runner["targets"], runner["gross"]), (2, 24))
        self.assertEqual((timed["timed"], timed["gross"], timed["unresolved"]), (1, 2, 1))

    def test_missing_selected_leg_stops_entries_and_known_entries_remain_matched(self):
        for n, leg in [(36, "entry"), (41, "exit")]:
            bars = flat(n)
            bars[36:41, 1] = 100.08  # Quick could have closed if the entry was known.
            p = session(bars)
            scores = np.zeros((len(p.t), 4, 6))
            scores[0, 3, 2] = 2
            scores[1:, 3, 0] = 2
            info, results, _ = evaluate(p, scores)
            daily, trades, gaps, opportunities = results[LABEL]
            self.assertEqual(opportunities, len(p.t))
            self.assertEqual(daily[DAY], 0)
            self.assertFalse(trades)
            self.assertEqual([g["missing"] for g in gaps], [leg])
            self.assertFalse(info["checks"]["All selected trades resolved"])
            self.assertEqual(info["exits"][1]["unresolved"], 1)
            quick, runner, timed = info["matched_exits"]
            self.assertEqual(quick["targets"], int(leg == "exit"))
            for row in (runner, timed):
                self.assertEqual(row["unresolved"], int(leg == "exit"))

    def test_three_month_block_includes_idle_days_and_weights_by_day(self):
        daily = {DAY: 0, "2020-01-03": 10, "2020-02-03": 0, "2020-03-02": -2}
        self.assertEqual(paired_interval(daily), [2, 2])
