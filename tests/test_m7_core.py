"""Synthetic tests for Model 7's decision clocks, forecasts and shared capital."""

from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))

if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m7_account as book
    from quant import m7_learn as learn
    from quant import m7_state as state

DAY = "2024-01-02"
NEXT = "2024-01-03"


def tape(t):
    p = 5000 + np.arange(len(t)) * 0.25
    return np.column_stack([t, p, 3 * p, p / 2, p / 250, np.full(len(t), 2)])


@skipUnless(RESEARCH, "requires research extra")
class State(TestCase):
    def test_all_lags_are_invariant_to_later_marks_and_anchors(self):
        a = tape(np.arange(50000, 58001, 10))
        trigger = np.array([55790, 55800, 55860])
        full = state.market(DAY, a, trigger, np.full(3, 2))
        for i, t in enumerate(trigger):
            prefix = state.market(DAY, a[a[:, 0] <= t], trigger[i : i + 1], np.array([2]))
            pd.testing.assert_frame_equal(prefix, full.iloc[[i]].reset_index(drop=True))
        self.assertEqual(full.m_has_open.tolist(), [0, 1, 1])
        self.assertEqual(full.m_from_open.tolist(), [0, 0, 0.75])
        for lag in (60, 300, 1800, 5400):
            np.testing.assert_allclose(full[f"m_es{lag}"], 0.75 * np.sqrt(lag / 60))
            np.testing.assert_array_equal(full[f"m_flow{lag}"], 1)
        np.testing.assert_allclose(full.m_vwap60, 0.3125)

    def test_gap_invalid_volume_and_missing_peer_have_distinct_masks(self):
        a = tape(np.arange(0, 401, 10))
        a = a[a[:, 0] != 200]
        a[-2, 5] = 50000
        a[-1, 2] = np.nan
        z = state.market(DAY, a, np.array([400]), np.ones(1)).iloc[0]
        self.assertEqual((z.m_valid300, z.m_es300, z.m_has_evening), (0, 0, 0))
        self.assertEqual((z.m_valid60, z.m_es60, z.m_rtyok60), (1, 1.5, 1))
        self.assertEqual((z.m_nqok60, z.m_gap60, z.m_agree60), (0, 0, 0))
        self.assertEqual((z.m_flowok60, z.m_flow60, z.m_vwap60), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "Missing trigger"):
            state.market(DAY, a, np.array([200]), np.ones(1))

    def test_stale_run_restarts_price_history_at_three_minutes(self):
        a = tape(np.arange(242))
        a[:181, 1] = 5000
        a[181:, 1] = 5000 + np.arange(1, 62) * 0.25
        # The first fresh mark is at 181, so a full minute is available at 241.
        z = state.market(DAY, a, np.array([179, 180, 240, 241]), np.ones(4))
        self.assertEqual(z.m_valid60.tolist(), [1, 0, 0, 1])
        self.assertEqual(z.m_es60.tolist(), [0, 0, 0, 15])

    def test_publication_and_batch_counts_use_trigger_time(self):
        a = tape(np.arange(8099, 9901))
        events = pd.DataFrame(
            dict(
                trigger=[8099, 8100, 8100, 9899, 9900],
                atr=2,
                d=-1,
                trigger_mark=5000,
                plan=["sweep", "reject", "break", "retest", "break"],
            )
        )
        daily = {"m_known": 1, "m_vix_z": -2}
        z = state.prepare(DAY, a, events, daily, prior_close=5005)
        self.assertEqual(z.m_vix_z.tolist(), [0, -2, -2, -2, -2])
        self.assertEqual(z.m_known.tolist(), [0, 1, 1, 1, 1])
        self.assertEqual(z.z_recent.tolist(), [1, 3, 3, 3, 2])
        self.assertEqual(z.z_plan_break.tolist(), [0, 0, 1, 0, 1])
        np.testing.assert_array_equal(z.m_from_prior, -2.5)
        prefix = state.prepare(DAY, a[:2], events.iloc[:3], daily, prior_close=5005)
        pd.testing.assert_frame_equal(prefix, z.iloc[:3])
        with self.assertRaisesRegex(ValueError, "Out of order"):
            state.prepare(DAY, a, events.iloc[::-1], daily)


def history():
    # Only m_signal varies in the linear design. A fourfold increase in recent
    # activity offsets the 730-day age difference, giving equal training weights.
    predictors = """
        x_market_prior_week_move x_market_prior_move x_market_opening_move x_market_clock_vol
        x_mem_count r_move r_pressure r_new_ctx_opt_dimbalance r_efficiency r_pressure_15
        r_candle_wick r_returns m_es60 m_last_hour m_from_prior m_vix_z m_europe m_open_hour
        m_es1800 m_skew_z m_vvix_z m_agree1800 m_rvx_ratio_z m_gap1800 m_vxn_ratio_z m_flow300
        z_plan_reject z_plan_break z_plan_retest
    """
    return pd.DataFrame(
        dict.fromkeys(predictors.split(), 0)
        | dict(
            date=["2021-09-30"] + ["2023-09-30"] * 3,
            s=9000,
            trigger=9060,
            plan="sweep",
            z_d=-1,
            z_plan_sweep=1,
            z_recent=[1, 4, 4, 4],
            z_pts=[10, 6, 8, 6],
            m_signal=[1, -1, 0, 99],
            reason=["upper", "lower", "cancel", "unresolved"],
            gross=[50, -30, 0, np.nan],
        )
    )


@skipUnless(RESEARCH, "requires research extra")
class Forecast(TestCase):
    def test_normalized_long_labels_density_weights_and_dollar_blend(self):
        a = history()
        with patch.object(learn.m7_ml, "fit", return_value={}) as trees:
            model = learn.fit(a, 2024)
        x, y, w, dates = trees.call_args.args
        self.assertNotIn("gross", x)
        self.assertNotIn("reason", x)
        np.testing.assert_array_equal(dates, a.date[:3])
        np.testing.assert_array_equal(y, [1, -1, 0])
        np.testing.assert_allclose(w, 0.5 * 2 ** (-1 / 730))
        query = a.iloc[:2].assign(date=["2023-10-01", "2024-12-31"])
        with patch.object(learn.m7_ml, "predict", return_value=np.array([-0.5, 0.5])):
            out = learn.predict(model, query.drop(columns=["gross", "reason"]))
            dirty = learn.predict(model, query.assign(gross=np.inf, reason="unknown"))
        pd.testing.assert_frame_equal(out, dirty)
        # With one standardized feature the ridge shrinkage is 1 / (1 + 0.2).
        np.testing.assert_allclose(out.linear, np.array([50, -30]) / 1.2)
        np.testing.assert_allclose(out.trees, [-25, 15])
        np.testing.assert_allclose(out.blend, [25 / 3, -5])

    def test_training_and_prediction_boundaries(self):
        a = history()
        for bad, error in (
            (a.iloc[::-1], "History"),
            (a.assign(date="2023-10-01"), "History"),
            (a.assign(reason="time"), "Unknown label"),
            (a.assign(gross=0), "Unknown label"),
            (a.assign(m_signal=np.inf), "Nonfinite"),
        ):
            with self.assertRaisesRegex(ValueError, error):
                learn.fit(bad, 2024)
        model = dict(year=2024, cutoff="2023-10-01", fields=list(learn.fields(a)))
        for day in ("2023-09-30", "2025-01-01"):
            with self.assertRaisesRegex(ValueError, "outside"):
                learn.predict(model, a.assign(date=day))
        with self.assertRaisesRegex(ValueError, "Different predictors"):
            learn.predict(model, a.assign(date=DAY, m_new=0))

    def test_each_limit_uses_only_prior_session_peaks_net_of_cost(self):
        days = pd.bdate_range("2023-11-01", periods=20).strftime("%Y-%m-%d")
        a = pd.DataFrame(
            dict(
                date=[*days, DAY, DAY, NEXT],
                trigger=50000,
                blend=-np.arange(23) - 3.72,
                linear=20,
                trees=-1,
            )
        )
        a.loc[20:21, "blend"] = [0, -1000]
        out = learn.apply_limits(a, 2024)
        self.assertEqual(out.date.tolist(), [DAY, DAY, NEXT])
        np.testing.assert_allclose(out.blend_limit, [4.75, 4.75, 5])
        np.testing.assert_allclose(out.linear_limit, 16.28)
        np.testing.assert_array_equal(out.trees_limit, 0)
        with self.assertRaisesRegex(ValueError, "Insufficient calibration"):
            learn.apply_limits(a.iloc[1:], 2024)


def offer(t, score=10, *, day=DAY, contact=None, plan="sweep", pts=10, gross=5, reason="time"):
    row = dict.fromkeys(book.STATE, 1)
    row.update(
        date=day,
        trigger=t,
        s=t if contact is None else contact,
        plan=plan,
        z_pts=pts,
        blend=score,
        linear=score,
        trees=score,
        blend_limit=0.0,
    )
    for prefix, delay in (("", 6), ("slow_", 12)):
        path = dict(
            entry_s=t + delay,
            entry=5000,
            exit_s=t + 60,
            exit=5000 + gross / 5,
            reason=reason,
            gross=gross,
            barrier_s=None,
        )
        row.update({prefix + k: v for k, v in path.items()})
    return row


def assembled(rows):
    a = pd.DataFrame(rows)
    forecasts = a[book.IDENTITY + [*learn.NAMES, "blend_limit"]]
    return book.assemble(a, forecasts)


def replay(rows, scenario="normal", control=None):
    return book.account(assembled(rows), "blend", scenario, control)


@skipUnless(RESEARCH, "requires research extra")
class Account(TestCase):
    def test_misaligned_duplicates_and_invalid_clocks(self):
        a = pd.DataFrame([offer(10000), offer(12000)])
        with self.assertRaisesRegex(ValueError, "Misaligned"):
            book.assemble(a, a[book.IDENTITY].iloc[::-1].reset_index(drop=True))
        with self.assertRaisesRegex(ValueError, "Misaligned"):
            assembled([offer(10000)] * 2)
        for bad in (
            offer(10000, contact=10001),
            offer(10000) | dict(exit_s=10000),
            offer(10000, score=np.nan),
            offer(10000) | dict(blend_limit=-1),
        ):
            with self.assertRaises(ValueError):
                replay([bad])

    def test_first_feasible_batch_then_magnitude_contact_and_plan(self):
        rows = [
            offer(9000, -3.72),
            offer(10000, 100, pts=24),
            offer(10000, 14, contact=9900, plan="sweep"),
            offer(10000, 15, contact=9990, plan="sweep"),
            offer(10000, -15, contact=9950, plan="reject", gross=50),
            offer(10000, 15, contact=9950, plan="break", gross=100),
            offer(11000, 500),
        ]
        out = replay(rows[::-1])
        self.assertEqual(out.plan.tolist(), ["reject"])
        self.assertEqual(out.side.tolist(), [-1])
        self.assertEqual(out.net.tolist(), [-53.72])
        pd.testing.assert_frame_equal(out, replay(rows[:-1]))

    def test_signed_barriers_and_matched_controls(self):
        rows = [
            offer(40000, -10, gross=-50, reason="lower"),
            offer(60000, 10, gross=50, reason="upper"),
        ]
        for control, sides, reasons in (
            (None, [-1, 1], ["target", "target"]),
            ("opposite", [1, -1], ["stop", "stop"]),
            ("long", [1, 1], ["stop", "target"]),
            ("short", [-1, -1], ["target", "stop"]),
        ):
            with self.subTest(control=control):
                out = replay(rows, control=control)
                self.assertEqual(out.side.tolist(), sides)
                self.assertEqual(out.reason.tolist(), reasons)
                np.testing.assert_array_equal(out.target, 5000 + 10 * np.array(sides))
                np.testing.assert_array_equal(out.stop, 5000 - 10 * np.array(sides))
                np.testing.assert_allclose(out.net, np.array([-50, 50]) * sides - 3.72)

    def test_trigger_window_contact_cooldown_and_delayed_path(self):
        rows = [
            offer(55799) | dict(slow_exit_s=55860),
            offer(56200, 100, contact=56158),
            offer(56200, 20, contact=56159),
            offer(56200, 10, contact=56160) | dict(slow_gross=-25),
            offer(66600, contact=66599),
            offer(68000, 200),
        ]
        normal = replay(rows)
        self.assertEqual(normal.window.tolist(), [0, 1, 2])
        self.assertEqual(normal.s.tolist(), [55799, 56159, 66599])
        delayed = replay(rows, "both")
        self.assertEqual(delayed.s.tolist(), [55799, 56160, 66599])
        self.assertEqual(delayed.entry_s.iloc[0], 55811)
        self.assertEqual(delayed.net.iloc[1], -31.22)

    def test_risk_includes_fees_and_daily_losses_but_cash_persists(self):
        rows = [offer(40000, gross=-192.5), offer(60000, pts=20), offer(61000, pts=19)]
        # The first loss leaves $103.78 under normal fees and $101.28 under stress.
        for scenario, second, risk in (("normal", 60000, 103.72), ("fees", 61000, 101.22)):
            out = replay(rows, scenario)
            self.assertEqual(out.s.tolist(), [40000, second])
            self.assertEqual(out.risk.iloc[1], risk)
        days = pd.bdate_range(DAY, periods=60).strftime("%Y-%m-%d")
        out = replay([offer(40000, day=d, gross=-196.25) for d in days])
        self.assertEqual(out.date.tolist(), days[:51].tolist())
        self.assertEqual(out.balance.iloc[-2:].tolist(), [20001.50, 19801.53])

    def test_session_lock_and_scheduled_days_with_no_fills(self):
        for reason, gross, balance in (
            ("cancel", 0, 30000),
            ("gap", -5, 29991.28),
            ("unresolved", np.nan, 30000),
        ):
            with self.subTest(reason=reason):
                out = replay(
                    [
                        offer(50000, gross=gross, reason=reason),
                        offer(60000),
                        offer(70000),
                        offer(50000, day=NEXT),
                    ]
                )
                self.assertEqual(out.reason.tolist(), [reason, "time"])
                self.assertEqual(out.balance.iloc[0], balance)
                report = book.summary(out, ["2023-12-29", DAY, NEXT])
                self.assertEqual(report["unresolved"], int(reason == "unresolved"))
                self.assertEqual(report["annual"]["2023"]["counts"], [1, 0, 0, 0])
                active = 2 if reason == "gap" else 1
                self.assertEqual(report["counts"], [3 - active, active, 0, 0])
                self.assertEqual(report["coverage"], active / 3)

    def test_choice_orders_resolution_annual_qualification_coverage_then_lower_bound(self):
        def table(coverage, lower, frequency=1, unresolved=0):
            annual = {
                "2022": dict(frequency=3, coverage=1),
                "2023": dict(frequency=frequency, coverage=coverage),
            }
            return dict(
                normal=dict(annual=annual, ci=[lower, 100], unresolved=0),
                both=dict(unresolved=unresolved),
            )

        tables = dict(
            blend=table(1, 50, unresolved=1), linear=table(0.8, -5), trees=table(1, 20, 0.99)
        )
        self.assertEqual(book.choose(tables), "linear")
        tables["linear"] = table(0.79, 25)
        self.assertEqual(book.choose(tables), "trees")
        tables["linear"] = table(1, 2)
        tables["trees"] = table(0.8, 3)
        self.assertEqual(book.choose(tables), "trees")
        tables["blend"] = table(0.8, 3)
        self.assertEqual(book.choose(tables), "blend")
