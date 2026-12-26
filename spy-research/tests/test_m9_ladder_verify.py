"""Offline tests for the three-contract accounts using invented ledger entries."""

import unittest

from quant import m9_ladder_verify as audit
from tests.test_m7_verify import DAY, stats
from tests.test_m9_dynamic_verify import alternatives


def ladder():
    return alternatives()["split"] | dict(
        policy="ladder",
        second_s=57670,
        second_reason="target",
        second_net=26.28,
        gross=25,
        net=13.84,
        cost=11.16,
        risk=71.16,
        high=75,
        low=-5,
        intra_drawdown=50,
        early_s=None,
        early_choice="",
        prior=0,
        refit=1,
        train_n=50,
        est_gross=20,
        selected=5,
    )


class ThreeContractAudit(unittest.TestCase):
    def test_settlement_chronology_cash_and_path_bounds(self):
        r = ladder()
        marks = {}
        audit.settlement(r, 6, 372, marks)
        self.assertEqual(marks[DAY, 57670], 5006)
        for changes in (
            dict(entry=5001),
            dict(first_reason="gap"),
            dict(second_s=57647),
            dict(second_s=57648),
            dict(second_net=26.29),
            dict(risk=47.44),
            dict(cost=7.44),
            dict(gross=25.01),
            dict(selected=8),
            dict(early_s=57650),
            dict(high=70),
            dict(low=1.25),
            dict(intra_drawdown=48.75),
        ):
            with self.subTest(changes), self.assertRaises(ValueError):
                audit.settlement(r | changes, 6, 372, marks.copy())

    def test_missing_leg_blocks_whole_position(self):
        r = ladder() | dict(
            selected=0,
            last_reason="unresolved",
            reason="unresolved",
            exit_s=82800,
            cost=0,
            gross=None,
            net=None,
            first_net=None,
            second_net=None,
            last_net=None,
            low=None,
            high=None,
            intra_drawdown=None,
        )
        audit.settlement(r, 6, 372, {})
        for change in (dict(selected=1), dict(second_net=26.28), dict(net=0), dict(exit_s=82799)):
            with self.assertRaises(ValueError):
                audit.settlement(r | change, 6, 372, {})

    def test_entry_bitmasks_budget_and_instant_reuse(self):
        r = ladder()
        batch = [
            r,
            r | dict(idx=1, trigger=r["exit_s"] - 1, selected=0),
            r | dict(idx=2, trigger=r["exit_s"], exit_s=58000, selected=3, prior=1, refit=0),
        ]
        for gate, indices in (("all", [0, 2]), ("prior", [2]), ("refit", [0])):
            chosen, flags = audit.replay(batch, gate)
            self.assertEqual(list(chosen), indices)
            self.assertEqual(flags["attempts"], len(indices))
        with self.assertRaisesRegex(ValueError, "screen"):
            audit.replay([r | dict(selected=7)], "prior")
        blocked = r | dict(idx=1, trigger=58000, selected=0)
        _, flags = audit.replay([r | dict(net=-240), blocked], "all")
        self.assertEqual(flags["risk_skips"], 1)
        _, flags = audit.replay([r | dict(reason="gap"), blocked], "all")
        self.assertEqual(flags["risk_skips"], 0)
        _, flags = audit.replay([r | dict(net=-10001), blocked | dict(date="2023-01-04")], "all")
        self.assertTrue(flags["suspended"])
        self.assertEqual(flags["suspended_skips"], 1)

    def test_fixed_and_learned_decisions(self):
        r = ladder()
        group = {k: r | dict(policy=k) for k in audit.POLICIES}
        for policy, fields in zip(("first", "second", "runners"), audit.LEGS, strict=True):
            for keys in audit.LEGS:
                group[policy].update(zip(keys, audit.values(r, fields), strict=True))
            group[policy]["reason"] = group[policy]["last_reason"]
        group["managed"].update(fill_choice="hold")
        group["dynamic"].update(touch_choice="trail", fill_choice="hold")
        decisions = {("fill", "normal", 0): (DAY, "hold"), ("touch", "normal", 0): (DAY, "trail")}
        audit.choices(group, decisions.copy())
        for policy, changes in (
            ("managed", dict(fill_choice="close")),
            ("dynamic", dict(touch_choice="lock")),
            ("ladder", dict(second_net=25.03)),
            ("step", dict(first_s=57649)),
            ("early", dict(exit_s=57800)),
        ):
            with self.subTest(policy), self.assertRaises(ValueError):
                audit.choices(group | {policy: group[policy] | changes}, decisions.copy())

    def test_drawdown_coverage_and_curve(self):
        days = [DAY, "2023-01-04"]
        r = ladder()
        out = stats(days, r | dict(balance=30013.84))
        fields = "date s trigger plan side entry_s entry first_s first_reason exit_s last_reason risk net".split()
        out.update(
            counts=[1, 1],
            max_per_day=1,
            gap_net=0,
            active_net_ex_gaps=13.84,
            worst_trade=13.84,
            worst_position={k: r[k] for k in fields},
            settlement_drawdown=23.72,
            marked_drawdown=50,
            marked_session_breaches=0,
            session_breaches=0,
            cap_breaches=0,
            net_without_best_two=0,
            partial=1,
            three_fills=1,
            passing=1,
            lock_losses=0,
            risk_overruns=0,
            overrun_usd=0,
            loss_total=0,
            gross_losers=0,
            cost_flips=0,
            first={"target": 1},
            last={"stop": 1},
            early_actions={},
            touch_actions={},
            fill_actions={},
            annual={"2023": dict(trades=1, frequency=0.5, coverage=0.5, net=13.84)},
            curve=[1384, 1384],
            risk_skips=0,
            risk_skip_days=0,
            suspended=False,
            suspended_skips=0,
        )
        audit.account(days, [r], "all", out, "example")
        for change in (
            dict(curve=[1384, 0]),
            dict(coverage=1),
            dict(three_fills=0),
            dict(marked_drawdown=49),
            dict(settlement_drawdown=0),
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                audit.account(days, [r], "all", out | change, "example")
