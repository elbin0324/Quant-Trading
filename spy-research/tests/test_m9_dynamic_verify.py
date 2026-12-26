"""Offline checks on invented two-MES signals and leg settlements."""

import tempfile
import unittest
from pathlib import Path

from quant import m9_dynamic_verify as audit
from tests.test_m6c_verify import write
from tests.test_m7_verify import DAY, stats


def alternatives():
    stop = dict(
        idx=0,
        stage="development",
        scenario="normal",
        date=DAY,
        s=57603,
        trigger=57624,
        plan="sweep",
        side=1,
        score=2,
        pts=4,
        risk=47.44,
        cost=7.44,
        entry=5000,
        entry_s=57630,
        touch_s=57645,
        runner_barrier_s=57700,
        first_s=57703,
        exit_s=57703,
        first_reason="stop",
        last_reason="stop",
        reason="stop",
        gross=-40,
        net=-47.44,
        first_net=-23.72,
        last_net=-23.72,
        low=-40,
        high=30,
        intra_drawdown=70,
        touch_choice="",
        fill_choice="",
        selected=1,
    )
    first = dict(first_s=57648, first_reason="target", first_net=11.28)
    take = (
        stop
        | first
        | dict(
            exit_s=57648,
            last_reason="target",
            reason="target",
            last_net=11.28,
            gross=30,
            net=22.56,
            low=0,
            intra_drawdown=0,
        )
    )
    split = stop | first | dict(gross=-5, net=-12.44, low=-5, intra_drawdown=35)
    tight = split | dict(
        exit_s=57660,
        last_reason="lock",
        last_net=0.03,
        gross=18.75,
        net=11.31,
        low=0,
        intra_drawdown=11.25,
    )
    adaptive = tight | dict(fill_choice="lock")
    values = stop, take, split, tight, adaptive, adaptive | dict(touch_choice="trail")
    return {k: r | dict(policy=k) for k, r in zip(audit.POLICIES, values, strict=True)}


class Dynamic(unittest.TestCase):
    def test_shared_marks_and_leg_cash(self):
        group = alternatives()
        marks = {}
        for path in group.values():
            audit.settlement(path, 6, 372, marks)
        audit.choices(group)
        for change in (
            dict(first_net=11.27),
            dict(risk=51.44),
            dict(cost=3.72),
            dict(touch_s=57646),
            dict(entry_s=57629),
            dict(entry=5001),
            dict(intra_drawdown=3),
            dict(gross=-7),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.settlement(group["split"] | change, 6, 372, marks.copy())

    def test_touch_and_fill_require_separate_decisions(self):
        group = alternatives()
        for key, change in (
            ("dynamic", dict(touch_choice="hold")),
            ("dynamic", dict(fill_choice="trail")),
            ("adaptive", dict(fill_choice="")),
            ("tighten", dict(exit_s=57649)),
            ("split", dict(last_net=-20)),
            ("runners", dict(touch_choice="lock")),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.choices(group | {key: group[key] | change})
        for r in group.values():
            r["runner_barrier_s"] = 57648
        with self.assertRaisesRegex(ValueError, "eligibility"):
            audit.choices(group)

    def test_same_contact_at_last_fill_and_no_count_limit(self):
        r = alternatives()["split"]
        rows = [r | dict(idx=i, trigger=58000 + i * 100, exit_s=58100 + i * 100) for i in range(5)]
        rows.insert(1, r | dict(idx=6, trigger=58099, selected=0))
        done, flags = audit.replay(rows)
        self.assertEqual(list(done), list(range(5)))
        self.assertEqual(flags["risk_skips"], 0)
        rows[1]["selected"] = 1
        with self.assertRaisesRegex(ValueError, "selection"):
            audit.replay(rows)

    def test_session_limit_gap_and_suspension(self):
        r = alternatives()["split"]
        next_row = r | dict(idx=1, trigger=58000, selected=0)
        for first, expected in ((r | dict(reason="gap"), 0), (r | dict(net=-280), 1)):
            _, flags = audit.replay([first, next_row])
            self.assertEqual(flags["risk_skips"], expected)
        _, flags = audit.replay([r | dict(net=-10001), next_row | dict(date="2023-01-04")])
        self.assertTrue(flags["suspended"])
        self.assertEqual(flags["suspended_skips"], 1)

    def test_settlement_drawdown_includes_first_leg(self):
        days = [DAY, "2023-01-04"]
        row = alternatives()["split"]
        out = stats(days, row | dict(balance=29987.56))
        fields = "date s trigger plan side entry_s entry first_s first_reason exit_s last_reason risk net".split()
        out.update(
            counts=[1, 1],
            max_per_day=1,
            gap_net=0,
            active_net_ex_gaps=-12.44,
            worst_trade=-12.44,
            worst_position={k: row[k] for k in fields},
            settlement_drawdown=23.72,
            marked_drawdown=35,
            marked_session_breaches=0,
            session_breaches=0,
            cap_breaches=0,
            net_without_best_two=0,
            partial=1,
            lock_losses=0,
            risk_overruns=0,
            overrun_usd=0,
            loss_total=-12.44,
            gross_losers=1,
            cost_flips=0,
            first={"target": 1},
            last={"stop": 1},
            touch_actions={},
            fill_actions={},
            annual={"2023": dict(trades=1, frequency=0.5, coverage=0.5, net=-12.44)},
            curve=[-1244, -1244],
            risk_skips=0,
            risk_skip_days=0,
            suspended=False,
            suspended_skips=0,
        )
        audit.account(days, [row], out, "split")
        with self.assertRaisesRegex(ValueError, "settlement_drawdown"):
            audit.account(days, [row], out | dict(settlement_drawdown=12.44), "split")

    def test_training_counts_ignore_stress_and_unresolved(self):
        rows = []
        expected = {}
        for idx, day in enumerate(("2021-01-04", "2021-01-05", "2022-01-04")):
            for scenario in audit.SCENARIOS:
                expected["fill", scenario, idx] = (day, "hold", idx != 1)
                rows.append(
                    dict(
                        idx=idx,
                        node="fill",
                        scenario=scenario,
                        date=day,
                        choice="hold",
                        train_n=int(idx == 2),
                        score_hold=0,
                        score_lock=0,
                        score_close=0,
                        score_trail=0,
                    )
                )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root / "actions.csv.gz", list(rows[0]), rows)
            audit.actions(root, expected.copy())
            rows[-1]["train_n"] = 2
            write(root / "actions.csv.gz", list(rows[0]), rows)
            with self.assertRaisesRegex(ValueError, "training"):
                audit.actions(root, expected.copy())
