"""Standard-library checks of the independent V14 replay on synthetic data."""

import unittest
from collections import Counter, defaultdict
from math import cos, pi, sin

from quant import m14_verify as audit
from tests.test_m13_verify import DAY, execution


def observation(trigger=60000, grid=False):
    t = trigger * 2 * pi / 86400
    result = dict.fromkeys(audit.TERMS[1:], 0.0)
    result.update(
        date=DAY,
        trigger=trigger,
        f_sin=sin(t),
        f_cos=cos(t),
        f_sin2=sin(2 * t),
        f_cos2=cos(2 * t),
        pts=8,
        n_long_net=-3.72,
        n_short_net=-3.72,
    )
    if grid:
        return result | dict(s=None, d=None, stage=None)
    result.update(
        execution(trigger),
        f_attack=-1,
        f_rule=-1,
        x_volume_ok=1,
        x_volume_surge=1.5,
        x_volume_pressure=0.5,
        g_eff=-0.5,
        f_volume=-1.5,
        f_body=-1.5,
        f_efficiency=-1.5,
        e_runway=1,
        signed_r=0.1,
        edge_r=0.1,
        market_r=-0.2,
        clock_r=0,
        market_side=-1,
        clock_side=1,
        p_long=0.28,
        p_short=-7.72,
        score=0.007,
        v14_side=1,
    )
    return result


def simulate(batch, balance=audit.START):
    orders = {(p, s): [] for p in audit.POLICIES for s in audit.SCENARIOS}
    funds = dict.fromkeys(orders, balance)
    statuses = defaultdict(Counter)
    audit.dispatch(batch, funds, orders, statuses)
    return orders, funds, statuses["model", "normal", DAY]


class PublicReplay(unittest.TestCase):
    def test_closed_form_penalty_includes_intercept(self):
        gram = [[2, 1], [1, 4]]
        a, b = 1602, 1604
        det = a * b - 1
        beta, df = audit.ridge(gram, [1, -2], 2)
        self.assertAlmostEqual(beta[0], (b + 2) / det)
        self.assertAlmostEqual(beta[1], (-2 * a - 1) / det)
        self.assertAlmostEqual(df, 2 - 1600 * (a + b) / det)
        self.assertEqual(gram, [[2, 1], [1, 4]])

    def test_weight_sharing_ties_and_unresolved_training_pairs(self):
        grid = observation(59400, grid=True)
        winning = observation() | dict(n_long_net=76.28)
        unknown = winning | dict(trigger=60100, n_short_net=None)
        later = observation(61200, grid=True)
        history = audit.History()
        history.add(DAY, [grid, winning, unknown, later])
        self.assertEqual(history.total["slots"], 2)
        self.assertEqual(history.sources["grid"]["ties"], 2)
        self.assertEqual(history.sources["events"]["unresolved"], 1)
        self.assertEqual(history.sources["events"]["weight"], 0.125)
        self.assertEqual(history.sources["grid"]["weight"], 0.375)
        self.assertAlmostEqual(history.gram[0][0], 0.5)
        self.assertAlmostEqual(history.rhs[0], 0.125)
        self.assertAlmostEqual(history.yy, 0.125)
        with self.assertRaisesRegex(ValueError, "training chronology"):
            history.audit("2024", {})

    def test_seed_and_duplicated_clocks(self):
        grid = observation(59400, grid=True)
        audit.seed(DAY, [grid])
        for change in (
            dict(d=1),
            dict(trigger=59411),
            dict(n_long_net=0),
            dict(n_short_net=-3.73),
            dict(f_body=1),
            dict(f_cos=0),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.seed(DAY, [grid | change])
        with self.assertRaisesRegex(ValueError, "duplicate seed"):
            audit.seed(DAY, [grid, grid])
        event = observation(59400)
        audit.common_clocks([grid, event])
        with self.assertRaisesRegex(ValueError, "same-clock"):
            audit.common_clocks([grid, event | dict(f_breadth=0.1)])
        with self.assertRaisesRegex(ValueError, "seed reaction"):
            audit.seed(DAY, [event])

    def test_refuse_erroneous_derived_terms(self):
        row = observation()
        audit.features(row, 82800)
        for change in (
            dict(f_sweep=-1),
            dict(f_attack=1),
            dict(f_retest=-1),
            dict(f_open_night=0.5),
            dict(f_efficiency=0.5),
            dict(f_volatility=1),
            dict(f_volume=1.5),
            dict(x_volume_ok=0),
            dict(f_gap=4.5),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.features(row | change, 82800)

    def test_missing_context_and_unverified_tail(self):
        row = observation() | dict.fromkeys(
            ("has_prior", "has_gap", "has_cash", "has_night", "has_breadth", "has_hour"),
            "False",
        )
        audit.availability(row)
        for change in (
            dict(f_location=1),
            dict(has_gap="True"),
            dict(has_breadth="True"),
            dict(f_cash=-1),
            dict(date="2026-08-03"),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.availability(row | change)
        audit.availability(row | dict(date="2026-08-03", quality="unverified"))

    def test_forecast_sign_and_strict_economic_approval(self):
        row = observation()
        fits = {p + "coef": [row[k], *([0] * (len(terms) - 1))] for p, terms, k, _ in audit.SPEC}
        audit.forecast(row, fits)
        for change in (
            dict(v14_side=-1),
            dict(signed_r=0.11),
            dict(p_short=0),
            dict(clock_side=-1),
            dict(market_side=1),
            dict(score=0.1),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.forecast(row | change, fits)
        for delta in (-1e-6, 0, 1e-13):
            self.assertEqual(audit.direction(row | dict(signed_r=(3.72 + delta) / 40), "model"), 0)
        self.assertEqual(audit.direction(row | dict(signed_r=-3.72001 / 40), "model"), -1)

    def test_policy_specific_rank_and_fixed_decision_at_stressed_costs(self):
        a = observation()
        b = a | dict(s=a["s"] - 1, signed_r=-0.15, market_r=0.11)
        orders, _, _ = simulate([a, b])
        for scenario in audit.SCENARIOS:
            self.assertEqual(orders["model", scenario][0]["s"], b["s"])
            self.assertEqual(orders["market", scenario][0]["s"], a["s"])
            self.assertFalse(orders["clock", scenario])
            self.assertEqual(orders["rule", scenario][0]["side"], -1)
            self.assertEqual(orders["inverse", scenario][0]["side"], 1)
        self.assertEqual(len(simulate([a])[0]["model", "both"]), 1)

    def test_still_occupied_until_gap_lock_is_observed(self):
        first = observation() | dict(n_long_reason="gap")
        orders, _, blocked = simulate([observation(67200), first, observation(61000)])
        self.assertEqual(blocked, dict(sent=1, occupied=1, halt=1))
        self.assertEqual(len(orders["model", "normal"]), 1)
        self.assertEqual(len(orders["model", "both"]), 2)

    def test_unpriced_order_remains_visible_and_session_cannot_reopen(self):
        first = observation() | dict(
            n_long_reason="unresolved",
            n_long_exit_s=82800,
            n_long_exit=None,
            n_long_net=None,
            n_long_gross=None,
            n_long_low=None,
            n_long_high=None,
            n_long_intra_drawdown=None,
        )
        orders, cash, blocked = simulate([first, observation(67200)])
        self.assertEqual(blocked, dict(sent=1, occupied=1))
        self.assertEqual(cash["model", "normal"], audit.START)
        self.assertIsNone(orders["model", "normal"][0]["net"])
        self.assertEqual(orders["model", "normal"][0]["reason"], "unresolved")

    def test_capital_floor_and_no_count_based_exit(self):
        batch = [observation(t) for t in range(25000, 61000, 7200)]
        orders, _, blocked = simulate(batch)
        self.assertEqual(blocked, dict(sent=5))
        self.assertEqual(len(orders["model", "normal"]), 5)
        orders, cash, blocked = simulate(batch, 2_004_372)
        self.assertEqual(blocked, dict(sent=1, floor=4))
        self.assertEqual(cash["model", "normal"], 2_004_000)
        self.assertEqual(len(orders["shadow", "normal"]), 5)
        self.assertFalse(orders["model", "both"])
