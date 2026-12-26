import json
from unittest import TestCase

from quant.sp_stats import describe, mde


def trade(date, net):
    return dict(date=date, net=net, gross=net + 4, side=1, mae=12, notional=50_000)


def sample(n=50, active_months=18):
    """Spread activity across three years, retaining the inactive months."""
    days = [
        f"{year}-{month:02d}-{day:02d}"
        for month in range(1, 13)
        for year in range(2023, 2026)
        for day in range(1, 4)
    ]
    daily = dict.fromkeys(days, 0.0)
    trades = []
    for i in range(n):
        date = days[3 * (i % active_months) + i // active_months]
        daily[date] += 5.0
        trades.append(trade(date, 5.0))
    return dict(
        daily=daily,
        trades=trades,
        paired=daily.copy(),
        stressed=50.0,
        unresolved=0,
        validation_daily={},
    )


class SpyStats(TestCase):
    def test_whole_month_ratio_and_paired_calendar(self):
        # Three $16 one-day months, three $0 three-day months. In six draws the
        # 2.5% and 97.5% quantiles select one and five profitable months.
        daily = {f"2023-{m:02d}-01": 16.0 for m in range(1, 4)}
        trades = [trade(date, net) for date, net in daily.items()]
        daily.update({f"2023-{m:02d}-0{d}": 0 for m in range(4, 7) for d in (1, 2, 3)})
        paired = {date: -daily[date] for date in reversed(daily)}
        r = describe(daily, trades, paired, 0, 0, {})
        self.assertEqual(r["interval"], [16 / 16, 80 / 8])
        self.assertEqual(r["paired_interval"], [-10, -1])
        self.assertEqual((r["mean_daily"], r["paired_mean_daily"]), (4, -4))
        self.assertEqual((r["n_days"], r["n_months"], r["active_months"]), (12, 6, 3))

    def test_ledger_statistics_and_drawdown_from_zero(self):
        a, b, c, d = "2023-09-01", "2023-09-05", "2023-10-02", "2024-01-02"
        daily = {d: 7, c: 0, b: -2, a: -3}
        trades = [trade(a, -3), trade(b, -2), trade(c, 4), trade(c, -4), trade(d, 7)]
        trades[3].update(side=-1, mae=20.0, notional=52_000.0)
        r = describe(daily, trades, daily, -8, 0, {})
        self.assertEqual(r["years"], {"2023": -5, "2024": 7})
        self.assertEqual((r["active_days"], r["n_trades"], r["active_months"]), (4, 5, 3))
        self.assertEqual((r["net"], r["gross"], r["costs"]), (2, 22, 20))
        self.assertEqual((r["net_per_trade"], r["gross_per_trade"]), (0.4, 4.4))
        self.assertEqual((r["worst_day"], r["worst_month"], r["drawdown"]), (-3, -5, 5))
        self.assertEqual((r["win_rate"], r["profit_factor"]), (2 / 5, 11 / 9))
        self.assertEqual((r["max_mae"], r["peak_notional"]), (20, 52_000))
        self.assertEqual(r["status"], "Inconclusive")

    def test_joint_gates_at_thresholds(self):
        r = describe(**sample())
        self.assertEqual((r["n_trades"], r["active_months"]), (50, 18))
        self.assertEqual(r["status"], "Further paper testing")
        self.assertTrue(all(r["checks"].values()))
        self.assertIsNone(r["profit_factor"])
        json.dumps(r, allow_nan=False)
        for data in (sample(n=49), sample(active_months=17), sample() | {"unresolved": 1}):
            self.assertEqual(describe(**data)["status"], "Inconclusive")

    def test_individual_failures(self):
        data = sample()
        no_edge = dict.fromkeys(data["daily"], 0.0)
        for failed, change in [
            ("stress_positive", {"stressed": 0}),
            ("paired_lower_positive", {"paired": no_edge}),
        ]:
            r = describe(**(data | change))
            self.assertFalse(r["checks"][failed])
            self.assertEqual(r["status"], "Reject")
        for row in data["trades"]:
            if row["date"].startswith("2025"):
                row["net"] = 0
                data["daily"][row["date"]] = 0
        r = describe(**data)
        self.assertTrue(r["checks"]["net_lower_positive"])
        self.assertFalse(r["checks"]["all_years_positive"])
        self.assertEqual(r["status"], "Reject")

    def test_zero_activity_and_input_integrity(self):
        daily = {"2023-01-03": 0, "2023-02-01": 0}
        r = describe(daily, [], daily, 0, 0, {})
        self.assertEqual(r["interval"], [0, 0])
        self.assertEqual(r["status"], "Inconclusive")
        self.assertIsNone(r["win_rate"])
        self.assertIsNone(r["net_per_trade"])
        json.dumps(r, allow_nan=False)
        with self.assertRaisesRegex(ValueError, "calendars"):
            describe(daily, [], {}, 0, 0, {})
        with self.assertRaisesRegex(ValueError, "ledger"):
            describe(daily, [trade("2023-01-03", 8)], daily, 0, 0, {})
        with self.assertRaisesRegex(ValueError, "outside"):
            describe(daily, [trade("2023-01-04", 8)], daily, 0, 0, {})
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            describe(daily, [], daily, float("nan"), 0, {})

    def test_mde_projects_validation_alone_to_36_months(self):
        # Equal-probability +/-$6 one-day months have a 36-month mean SD of $1.
        validation = {"2020-01-02": 6, "2020-02-03": -6}
        estimate = mde(validation)
        self.assertAlmostEqual(estimate, 2.80, delta=0.08)
        self.assertEqual(estimate, describe({}, [], {}, 0, 0, validation)["mde"])
        self.assertEqual(mde(dict.fromkeys(validation, 5.0)), 0)
        self.assertIsNone(mde({}))
