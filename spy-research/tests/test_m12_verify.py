"""Offline verifier tests using small ledger fixtures, separate from historical results."""

import unittest
from collections import Counter
from unittest.mock import patch

from quant import m12_verify as audit

DAY = "2024-01-02"


def signal(s=60000):
    return dict(
        date=DAY,
        s=s,
        d=1,
        stage=0,
        trigger=s,
        level=5000,
        mark=5000,
        kind="return",
        rule=1,
        atr=2,
        pts=4,
        x_clock_cash=1,
        x_level_near=1,
        placebo_level_near=0,
        g_speed_change=0.2,
        g_eff_change=0.3,
        p_long=1,
        p_short=0,
        p_wait=1,
        wait=False,
        best_side=1,
        trade_side=1,
        v12_side=1,
        geom_side=-1,
        geom_trade=0,
        geom_short=0,
        geom_long=-1,
        train_n=3,
        wait_n=2,
    )


def delayed(r):
    return r | dict(
        stage=1,
        trigger=r["s"] + 120,
        kind="timeout",
        rule=0,
        p_wait=None,
        wait=False,
        geom_long=None,
        geom_short=None,
        geom_side=0,
        geom_trade=0,
        wait_n=0,
        v12_side=int(r["wait"]),
    )


def fills(r):
    for prefix, delay, fee in audit.SCENARIOS.values():
        r[prefix + "entry_s"] = r["trigger"] + delay
        r[prefix + "entry"] = 5000
        for tag, side in (("fixed_", 1), ("long_", 1), ("short_", -1)):
            path = dict(
                exit_s=r["s"] + 600,
                exit=5001,
                reason="time",
                gross=side * 5,
                net=(500 * side - fee) / 100,
            )
            if tag != "fixed_":
                path.update(
                    low=min(0, side * 5),
                    high=max(0, side * 5),
                    intra_drawdown=max(0, -side * 5),
                    stop_s=None,
                )
            r.update({prefix + tag + k: v for k, v in path.items()})
    return r


def routed(batch, start=audit.START):
    orders = {(p, s): [] for p in audit.POLICIES for s in audit.SCENARIOS}
    audit.dispatch(DAY, batch, dict.fromkeys(orders, start), orders)
    return orders["v12", "normal"]


class OfflineReplay(unittest.TestCase):
    def test_wait_must_win_strictly_and_cannot_look_at_the_recheck(self):
        r = signal()
        audit.decision(r, None, 82800)
        audit.decision(delayed(r), r, 82800)
        for changes in (
            dict(wait=True),
            dict(rule=-1),
            dict(pts=3),
            dict(trade_side=0),
            dict(geom_trade=-1),
            dict(p_wait=2),
            dict(x_clock_cash=0),
        ):
            with self.subTest(changes), self.assertRaises(ValueError):
                audit.decision(r | changes, None, 82800)
        r.update(wait=True, p_wait=2, v12_side=0)
        audit.decision(r, None, 82800)
        audit.decision(delayed(r), r, 82800)
        for changes in (dict(v12_side=0), dict(trigger=60119), dict(p_wait=0), dict(level=4999)):
            with self.subTest(changes), self.assertRaises(ValueError):
                audit.decision(delayed(r) | changes, r, 82800)

    def test_wait_labels_include_missing_checks_and_skips_but_not_unresolved_choices(self):
        fits = {("2024", k): dict(n=n) for k, n in (("now", 3), ("later", 3), ("wait", 2))}
        history = {k: Counter() for k in fits}
        scored = Counter()
        a, b, c = (fills(signal(s)) for s in (60000, 61000, 62000))
        end_b = fills(delayed(b)) | dict(n_long_net=None)
        end_c = fills(delayed(c)) | dict(n_long_net=None, trade_side=0, p_long=0)
        audit.training(DAY, [a, b, end_b, c, end_c], fits, history, scored)
        self.assertEqual(history["2024", "wait"][DAY], 2)
        self.assertEqual(history["2024", "now"][DAY], 3)
        self.assertEqual(history["2024", "later"][DAY], 0)
        self.assertEqual(scored["2024", "later"], 2)
        with self.assertRaisesRegex(ValueError, "training"):
            audit.training(DAY, [a | dict(train_n=4)], fits, history, scored)

    def test_clock_and_cash_in_both_executions(self):
        r = fills(delayed(signal()))
        audit.paths(DAY, [r])
        for changes in (
            dict(z_entry_s=r["trigger"] + 11),
            dict(n_long_net=1.27),
            dict(n_short_high=-1.25),
            dict(n_long_exit_s=60720),
            dict(n_fixed_reason="stop"),
            dict(z_short_stop_s=60400),
            dict(z_short_exit=5002),
            dict(z_long_intra_drawdown=10),
        ):
            with self.subTest(changes), self.assertRaises(ValueError):
                audit.paths(DAY, [r | changes])
        # Another exported mark disproves the claim that the fill at +9s was the first.
        changed = r | dict(n_entry_s=r["trigger"] + 9)
        audit.paths(DAY, [changed])
        with self.assertRaisesRegex(ValueError, "entry delay"):
            audit.paths(DAY, [changed, fills(signal(r["trigger"] + 6))])

    def test_release_and_risk_only_at_decision(self):
        a = fills(signal())
        b = fills(delayed(signal(60480) | dict(wait=True)))
        c = fills(signal(60600))
        self.assertEqual([r["s"] for r in routed([a, b, c])], [60000, 60480])
        self.assertEqual(len(routed([a], 2_002_372)), 1)
        self.assertEqual(len(routed([a], 2_002_371)), 0)
        self.assertEqual(len(routed([a | dict(n_long_reason="gap"), b])), 1)
        self.assertEqual(len(routed([a | dict(n_long_reason="unresolved"), b])), 1)
        self.assertEqual(len(routed([a | dict(n_long_reason="cancel", n_long_gross=0), b])), 2)
        self.assertEqual(len(routed([a | dict(n_long_gross=-275), b])), 1)

    def test_paired_screen_counts_idle_calendar_days(self):
        scenarios = audit.SCENARIOS
        daily = {(p, s): Counter() for s in scenarios for p in ("v11", "v12")}
        stats = dict(net=0, ex_two=0, annual={}, unresolved=0, ci=[0, 0])
        result = dict(
            net=False,
            ex_two=False,
            years=False,
            complete=True,
            ci=False,
            vs_v11_ci=False,
            improvement=[0, 0],
        )
        result["pass"] = False
        report = dict(
            accounts={"v12": dict.fromkeys(scenarios, stats)},
            gates=dict.fromkeys(scenarios, result),
        )
        report["pass"] = False
        with patch.object(audit, "interval", wraps=audit.interval) as call:
            audit.gates(report, daily)
            self.assertEqual(len(call.call_args.args[1]), len(audit.CALENDAR))
        result["vs_v11_ci"] = True
        with self.assertRaisesRegex(ValueError, "screen"):
            audit.gates(report, daily)

    def test_boosted_forecasts_cannot_change_the_observed_paths(self):
        r = fills(signal())
        new = {k: r[k] for k in audit.BOOST}
        new.update(wait=True, p_wait=5, v12_side=0, n_long_net=100)
        (merged,) = audit.overlay([r], iter([new]))
        self.assertTrue(merged["wait"])
        self.assertEqual(merged["n_long_net"], r["n_long_net"])
        self.assertFalse(r["wait"])
        for shift in ([new | dict(stage=1)], [new | dict(trigger=60001)], []):
            with self.assertRaisesRegex(ValueError, "alignment"):
                list(audit.overlay([r], iter(shift)))

    def test_seed_cancellations_and_unresolved_selections(self):
        record = dict(
            parents=7,
            rechecks=6,
            selected=3,
            selected_dates=2,
            resolved=2,
            cancelled=1,
            unresolved=1,
            net=1.28,
            training_net=1.28,
            nonzero=1,
            nonzero_dates=1,
        )
        fits = {("2020", "later"): dict(scored=6, extra_scored=0), ("2021", "wait"): dict(n=6)}
        audit.check_seed(record, fits, clipped=False)
        for change in (
            dict(selected=1),
            dict(cancelled=0),
            dict(net=1.29),
            dict(training_net=2.53),
            dict(parents=6),
        ):
            with self.subTest(change), self.assertRaisesRegex(ValueError, "seed"):
                audit.check_seed(record | change, fits, clipped=False)

    def test_annual_marked_risk_charges_fee_at_entry(self):
        (order,) = routed([fills(signal())])
        days = [d for d in audit.CALENDAR if d.startswith("2024")]
        n = len(days)
        stats = dict(
            n=1,
            attempts=1,
            sessions=n,
            unresolved=0,
            gaps=0,
            active=1,
            gross=5,
            cost=3.72,
            drawdown=0,
            marked_drawdown=3.72,
            hit=1,
            hold=594,
            worst_day=0,
            frequency=1 / n,
            per_fill=1.28,
            net_without_best_day=0,
            net=1.28,
            per_day=1.28 / n,
            ci=audit.interval(days, {DAY: 128}),
        )
        self.assertEqual(audit.account(stats, [order], "sample", year="2024")[DAY], 128)
        with self.assertRaisesRegex(ValueError, "marked_drawdown"):
            audit.account(stats | dict(marked_drawdown=0), [order], "sample", year="2024")
