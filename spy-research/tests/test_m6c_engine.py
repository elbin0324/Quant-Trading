"""Synthetic clock, account and refit checks for the three-window simulation."""

from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd

from quant import m6_joint, m6c_engine
from quant.m6_exit import PLANS
from quant.m6_panel import META, PATH
from tools import m6c_fit

DAYS = pd.bdate_range("2023-12-04", periods=70).strftime("%Y-%m-%d")


def offer(s, trigger=None, plan="touch", score=1.0, *, day=DAYS[20], gross=10.0, pts=3):
    t = s if trigger is None else trigger
    row = dict.fromkeys(META, 1)
    row.update(date=day, s=s, trigger=t, plan=plan, score=score, pts=pts, trigger_mark=5000)
    for prefix, delay in (("", 6), ("slow_", 12)):
        path = dict.fromkeys(PATH, None)
        path.update(trigger_s=t, entry_s=t + delay, exit_s=t + 30, reason="time", gross=gross)
        row.update({prefix + k: v for k, v in path.items()})
    return row


def replay(rows, scenario="normal"):
    a = pd.DataFrame(rows)
    return m6c_engine.trades(a, scenario, a.score, np.zeros(len(a)))


class Thresholds(TestCase):
    def test_interpolated_daily_peaks_sparse_windows_and_expiry(self):
        rows = []
        for i, day in enumerate(DAYS):
            # Multiple triggers supply one maximum. Window 1 misses every other day.
            rows.extend([(day, 55000, -100), (day, 55799, i), (day, 66600, -1)])
            if i % 2 == 0:
                rows.append((day, 55800, 100 + i))
        a = pd.DataFrame(rows, columns=["date", "trigger", "score"]).sample(frac=1, random_state=6)
        a["limit"] = m6c_engine.thresholds(a, a.score)
        np.testing.assert_array_equal(a.limit, m6c_engine.thresholds(a, a.score.to_numpy()))
        limits = a.set_index(["date", "trigger"]).limit
        self.assertTrue(np.isnan(limits[DAYS[19], 55000]))
        # Linear interpolation at .25 * (20 - 1) on the prior maxima 0..19.
        self.assertEqual(limits[DAYS[20], 55000], 4.75)
        self.assertEqual(limits[DAYS[20], 55799], 4.75)
        self.assertEqual(limits[DAYS[63], 55000], 15.5)
        self.assertEqual(limits[DAYS[64], 55000], 16.5)
        self.assertTrue(np.isnan(limits[DAYS[38], 55800]))
        self.assertEqual(limits[DAYS[40], 55800], 109.5)
        self.assertEqual(limits[DAYS[20], 66600], 0.0)

    def test_current_peak_changes_tomorrow_only_and_never_replaces_a_prior_order(self):
        past = [offer(47000, day=d, score=i + 1) for i, d in enumerate(DAYS[:20])]
        today = [offer(47000, score=5.75), offer(48000, score=6)]

        def run(rows):
            a = pd.DataFrame(past + rows)
            a["cut"] = m6c_engine.thresholds(a, a.score)
            live = a.iloc[len(past) :]
            return live.cut.tolist(), m6c_engine.trades(live, "normal", live.score, live.cut)

        cuts, prefix = run(today)
        self.assertEqual(cuts, [5.75, 5.75])
        self.assertEqual(prefix.s.tolist(), [48000])  # Equality does not clear the threshold.
        tomorrow = offer(45000, day=DAYS[21], score=50)
        extended, later = run([*today, offer(49000, score=100), tomorrow])
        self.assertEqual(extended, [5.75, 5.75, 5.75, 6])
        pd.testing.assert_frame_equal(prefix, later.iloc[:1])
        # Lowering the entire current session's scores moves the next order statistic.
        quiet, orders = run([offer(47000, score=-1), offer(48000, score=0), tomorrow])
        self.assertEqual(quiet, [5.75, 5.75, 5])
        self.assertEqual(orders.date.tolist(), [DAYS[21]])

    def test_window_edges_and_invalid_clocks(self):
        t = [0, 55799, 55800, 66599, 66600, 82799]
        np.testing.assert_array_equal(m6c_engine.boundaries(t), [0, 0, 1, 1, 2, 2])
        for invalid in (-1, 82800):
            with self.assertRaises(ValueError):
                m6c_engine.thresholds(pd.DataFrame([offer(invalid)]), [1])


class Account(TestCase):
    def test_first_affordable_score_then_contact_then_plan(self):
        rows = [
            offer(8865, 9005, "break", 10, pts=25),  # Above the $120 position cap.
            offer(8975, 9005, "delay", 4),
            offer(8935, 9005, "sweep", 4),
            offer(8935, 9005, "reject", 4),
            offer(9700, score=100),
        ]
        for order in (rows, rows[::-1]):
            self.assertEqual(replay(order).plan.tolist(), ["reject"])
        rows[1]["score"] = 5
        self.assertEqual(replay(rows).plan.tolist(), ["delay"])
        self.assertTrue(replay([offer(9900, score=0)]).empty)

    def test_trigger_owns_window_even_if_fill_crosses_and_late_retests_are_stale(self):
        rows = [
            offer(55799) | dict(exit_s=55900),  # Entry after 09:30, next contact due 56200.
            offer(55799, 56260, "retest", 100),
            offer(56199, 56260, "break", 50),
            offer(56200, 56260, "reject", 2),
            offer(65000, score=200),
            offer(66570, 66600, "delay"),
            offer(70000, score=300),
            offer(2000, day=DAYS[21]),
        ]
        out = replay(rows[::-1])
        self.assertEqual(out.s.tolist(), [55799, 56200, 66570, 2000])
        self.assertEqual(out.window.tolist(), [0, 1, 2, 0])
        self.assertEqual(out.entry_s.iloc[0], 55805)

    def test_fees_reduce_budget_and_slow_exit_blocks_an_earlier_contact(self):
        # Normal remaining daily risk is $103.78. Higher fees leave $101.28.
        rows = [
            offer(55785, gross=-192.50) | dict(exit_s=55810, slow_exit_s=55840),
            offer(56115, 56145, "delay", 5, pts=20),
            offer(56145, pts=19) | dict(slow_gross=-10),
        ]
        for scenario, s, risk, fee, gross in (
            ("normal", 56115, 103.72, 3.72, 10),
            ("fees", 56145, 101.22, 6.22, 10),
            ("delay", 56145, 98.72, 3.72, -10),
            ("both", 56145, 101.22, 6.22, -10),
        ):
            with self.subTest(scenario=scenario):
                out = replay(rows, scenario)
                self.assertEqual(out.s.tolist(), [55785, s])
                self.assertEqual(out.risk.iloc[1], risk)
                self.assertEqual(out.cost.tolist(), [fee, fee])
                self.assertAlmostEqual(out.balance.iloc[1], 30000 - 192.50 + gross - 2 * fee)

    def test_locks_consume_the_day_even_when_another_order_would_win(self):
        for reason, gross, cost in (("cancel", 0, 0), ("unresolved", np.nan, 0), ("gap", -5, 3.72)):
            with self.subTest(reason=reason):
                out = replay(
                    [
                        offer(51000, gross=gross) | dict(reason=reason),
                        offer(57000, score=5, gross=100),
                        offer(68000, score=8, gross=150),
                        offer(45000, day=DAYS[21]),
                    ]
                )
                self.assertEqual(out.reason.tolist(), [reason, "time"])
                self.assertEqual(out.cost.tolist(), [cost, 3.72])
                self.assertEqual(out.balance.iloc[0], 29991.28 if reason == "gap" else 30000)
                self.assertEqual(pd.isna(out.net.iloc[0]), reason == "unresolved")

    def test_loss_budget_resets_but_cash_floor_persists(self):
        rows = []
        for day in DAYS:
            rows.append(offer(50000, day=day, pts=20, gross=-198.75))
            rows.append(offer(66000, day=day, pts=20))  # $97.53 left, needs $103.72.
        out = replay(rows)
        self.assertEqual(out.date.tolist(), DAYS[:50].tolist())
        self.assertEqual(out.balance.iloc[-2:].tolist(), [20078.97, 19876.50])


class Forecast(TestCase):
    def test_labels_use_planned_risk_and_keep_cancellations_and_unknowns(self):
        events, offers = [], []
        for i, (pts, gross, reason) in enumerate(
            [(3, 15, "time"), (6, 15, "stop"), (10, 0, "cancel"), (4, np.nan, "unresolved")]
        ):
            s = 10000 + i * 100
            event = dict(date=DAYS[0], s=s, pts=pts, x_strength=i)
            for plan in PLANS:
                event[plan + "_gross"] = 0.0
                event[plan + "_reason"] = "skip"
                event[plan + "_trigger_s"] = np.nan
            event.update(delay_gross=gross, delay_reason=reason, delay_trigger_s=s + 30)
            events.append(event)
            offers.append(dict(date=DAYS[0], s=s, plan="delay", trigger=s + 30, trigger_mark=5000))
        with (
            patch.object(m6c_fit, "read", return_value=pd.DataFrame(events)),
            patch.object(m6c_fit, "table", return_value=pd.DataFrame(offers[::-1])),
        ):
            rows = m6c_fit.training_rows(2023)
        np.testing.assert_array_equal(rows.y, [np.nan, 0, 0.5, 1])
        self.assertEqual(rows.x_strength.tolist(), [3, 2, 1, 0])

    def test_no_quarter_or_live_labels_or_future_features_enter_the_fit(self):
        cutoff = "2023-10-01"
        rng = np.random.default_rng(607)
        features = [*m6_joint.REACTION, *m6_joint.CONTEXT]
        a = pd.DataFrame(rng.normal(size=(30, len(features))), columns=features)
        a["date"] = np.repeat(["2022-03-01", "2023-09-29", cutoff, DAYS[20], DAYS[21]], 6)
        a["plan"] = list(PLANS) * 5
        a["y"] = a.x_strength * a.r_move
        a.loc[0, "y"] = np.nan
        with self.assertRaises(ValueError):
            m6c_fit.fit(a.iloc[:13], cutoff)
        model = m6c_fit.fit(a.iloc[:12], cutoff)
        self.assertEqual((model["training"], model["unresolved"]), (11, 1))
        future = a.iloc[12:].copy()
        scores = m6c_fit.score(model, future.drop(columns="y"))
        np.testing.assert_allclose(scores, m6_joint.forecast(a, cutoff), atol=1e-12, rtol=0)
        future["y"] = "unobserved"
        future.loc[future.date == DAYS[21], features] = 1e8
        np.testing.assert_allclose(
            m6c_fit.score(model, future)[:12], scores[:12], atol=1e-12, rtol=0
        )
