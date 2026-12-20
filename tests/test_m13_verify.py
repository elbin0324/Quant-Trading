"""Synthetic, standard-library fixtures for the independent Model 13 replay."""

import unittest
from collections import Counter, defaultdict

from quant import m13_verify as audit

DAY = "2024-01-02"


def offer(trigger=60000):
    """A break with negative net forecasts but enough directional separation."""
    return dict(
        date=DAY,
        s=trigger - 200,
        d=-1,
        stage=1,
        trigger=trigger,
        origin_s=40000,
        pivot_s=50000,
        turn_s=53000,
        base_trigger=trigger,
        visit_s=trigger - 200,
        kind="break",
        rule=-1,
        mark=4998,
        level=5000,
        atr=1,
        current_atr=1,
        pts=8,
        band=0.5,
        excursion=4,
        x_clock_cash=1,
        quality="aligned",
        e_sweep=0,
        p_follow=0.25,
        mag_r=0.5,
        raw_common_r=-0.4,
        common_r=-0.2,
        edge_r=0.25,
        p_long=-1.72,
        p_short=-21.72,
        score=-1.72 / 40,
        cutoff=0.25,
        best_side=1,
        v13_side=1,
    )


def execution(trigger=60000):
    r = offer(trigger)
    for prefix, delay, fee in audit.SCENARIOS.values():
        r[prefix + "entry_s"] = trigger + delay
        r[prefix + "entry"] = r["mark"]
        for tag in ("fixed_", "long_", "short_"):
            path = prefix + tag
            for control in ("",) if tag == "fixed_" else ("", *audit.CONTROLS):
                due = trigger + 600 if control == "quick_" else min(trigger + 7200, 82770)
                outcome = dict(exit_s=due, exit=r["mark"], reason="time", gross=0, net=-fee / 100)
                r.update({path + control + k: v for k, v in outcome.items()})
            if tag != "fixed_":
                r.update({path + k: 0 for k in audit.BOUNDS})
                r[path + "stop_s"] = None
    return r


def route(batch, balance=audit.START):
    orders = {(p, s): [] for p in audit.POLICIES for s in audit.SCENARIOS}
    balances = dict.fromkeys(orders, balance)
    statuses = defaultdict(Counter)
    audit.dispatch(batch, balances, orders, statuses)
    return orders, statuses["model", "normal", DAY]


class OfflineVerification(unittest.TestCase):
    def test_cost_and_selection_are_independent(self):
        r = offer()
        audit.decision(r, 0.25)
        audit.decision(r | dict(cutoff=0.26, v13_side=0), 0.26)
        for change in (
            dict(v13_side=0),
            dict(cutoff=0.2),
            dict(common_r=-0.4),
            dict(best_side=-1),
            dict(d=1),
            dict(p_long=1),
            dict(score=1),
            dict(edge_r=0.26),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.decision(r | change, 0.25)
        orders, _ = route([execution()])
        self.assertEqual(len(orders["model", "normal"]), 1)
        self.assertEqual(len(orders["economic", "normal"]), 0)

    def test_calibration_counts_idle_dates_and_ties_choose_smallest_tail(self):
        days = [DAY, "2024-01-03"]
        r = execution()
        rows = [r, execution(60001), execution(67200), execution(74400)]
        # All four tied at the cutoff. One is occupied. One day has no signals.
        expected = dict(k=1, n=4, sessions=2, total=3, outside=1, objective=59, cutoff=0.25)
        self.assertEqual(audit.calibrate(rows, days), expected)
        r["n_long_net"] = -1e6
        self.assertEqual(audit.calibrate(rows, days), expected)
        r["n_long_reason"] = "gap"
        self.assertEqual(audit.calibrate(rows, days)["total"], 1)
        self.assertEqual(audit.cutoff(list(range(20)), 10), 19)
        self.assertIsNone(audit.cutoff([], 10))

    def test_training_additions_split_at_october_and_need_paired_labels(self):
        census = audit.Census()
        r = execution() | dict(date="2023-09-29", n_long_net=6.28)
        census.add(r)
        census.add(r | dict(date="2023-10-02", n_short_net=None))
        self.assertEqual(census.growth["2024"]["contrast_n"], 1)
        self.assertEqual(census.growth["2024"]["contrast_mass_r"], 0.125)
        self.assertEqual(census.growth["2025"]["unresolved"], 1)
        self.assertFalse(census.days["2025"])

    def test_retest_must_follow_a_public_break(self):
        r, parents = offer(), {}
        later = r | dict(stage=2, visit_s=60100, trigger=60200, kind="fail", rule=1, mark=5002)
        with self.assertRaisesRegex(ValueError, "retest"):
            audit.signal(later, parents, 82800)
        audit.signal(r, parents, 82800)
        audit.signal(later, parents, 82800)
        for change in (
            dict(visit_s=60000),
            dict(base_trigger=60001),
            dict(kind="sweep"),
            dict(pts=9),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.signal(later | change, parents, 82800)
        marks = {60000: 4998, 60030: 5000, 60100: 5000}
        with self.assertRaisesRegex(ValueError, "first retest"):
            audit.reaction(later, marks, sorted(marks))

    def test_primary_and_counterfactual_clocks_and_cash(self):
        r = execution(78500)
        audit.paths(DAY, [r])
        for change in (
            dict(z_entry_s=78511),
            dict(n_short_exit_s=82769),
            dict(z_long_net=-3.72),
            dict(n_short_quick_exit_s=79102),
            dict(n_long_target_reason="target"),
            dict(n_short_trail_net=-3.71),
            dict(n_short_stop_s=81100),
            dict(n_long_intra_drawdown=1.25),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.paths(DAY, [r | change])

    def test_release_locks_budget_and_no_fill_count_limit(self):
        first, second = execution(), execution(67200)
        orders, reasons = route([second, execution(60001), first])
        self.assertEqual(reasons, dict(sent=2, occupied=1))
        self.assertEqual([r["trigger"] for r in orders["model", "normal"]], [60000, 67200])
        for reason in ("gap", "unresolved"):
            _, blocked = route([first | dict(n_long_reason=reason), second])
            self.assertEqual(blocked, dict(sent=1, halt=1))
        _, blocked = route([first | dict(n_long_gross=-260), second])
        self.assertEqual(blocked, dict(sent=1, loss_budget=1))
        orders, blocked = route([first], 2_004_371)
        self.assertEqual(blocked, dict(floor=1))
        self.assertEqual(len(orders["shadow", "normal"]), 1)
        orders, blocked = route([first], 2_004_372)
        self.assertEqual(blocked, dict(sent=1))
        self.assertFalse(orders["model", "both"])
        orders, _ = route([execution(t) for t in range(56000, 80000, 7200)])
        self.assertEqual(len(orders["model", "normal"]), 4)

    def test_distribution_preserves_zeros_and_open_upper_bin(self):
        days = ["a", "b", "c", "d", "e", "f"]
        counts = Counter(a=1, b=2, c=3, d=7)
        result = audit.activity(counts, days)
        self.assertEqual(result["hist"], [2, 1, 1, 1, 1])
        self.assertFalse(result["pass"])
        self.assertEqual(result["maximum"], 7)
        counts["f"] = 1
        self.assertTrue(audit.activity(counts, days)["pass"])

    def test_prior_overlay_preserves_the_gate_and_tie_breaks(self):
        r = offer()
        extra = {k: r[k] for k in audit.ID}
        extra.update(prior_long=0.25, blend_long=0.5, prior_side=1)
        self.assertEqual(list(audit.overlay([r], iter([extra]))), [r])
        closed = r | dict(v13_side=0)
        self.assertEqual(list(audit.overlay([closed], iter([extra]))), [])
        for change in (dict(prior_side=-1), dict(trigger=0), dict(blend_long=0.51)):
            with self.assertRaises(ValueError):
                list(audit.overlay([r], iter([extra | change])))
