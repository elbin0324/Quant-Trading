"""Adversarial account clocks and publication cutoffs for the joint trigger policy."""

from unittest import TestCase

import numpy as np
import pandas as pd

from quant.m6_panel import META, PATH
from quant.m6_trigger import orders
from tools.m6_offers import prefix


def offer(s, trigger, plan="break", score=1, pts=3, reason="time", gross=10):
    row = dict.fromkeys(META, 1)
    row.update(
        date="2023-06-05",
        s=s,
        trigger=trigger,
        plan=plan,
        trigger_mark=5000.0,
        score=score,
        prior=-1,
        pts=pts,
    )
    run = dict.fromkeys(PATH, None)
    run.update(
        reason=reason, trigger_s=trigger, entry_s=trigger + 6, exit_s=trigger + 30, gross=gross
    )
    row.update(run)
    row.update({"slow_" + k: v for k, v in run.items()})
    return row


class Accounts(TestCase):
    def test_simultaneous(self):
        a = pd.DataFrame(
            [
                offer(105, 130, score=5, pts=25),
                offer(100, 130, score=3),
                offer(130, 130, "touch", score=4),
            ]
        )
        self.assertEqual(orders(a, "joint", "normal").plan.tolist(), ["touch"])
        self.assertEqual(orders(a, "prior", "normal").shape[0], 0)
        a.loc[2, "score"] = 3
        self.assertEqual(orders(a, "joint", "normal").plan.tolist(), ["break"])

    def test_setup_lifetime_and_cooldown(self):
        a = pd.DataFrame(
            [
                offer(100, 115, score=1),
                offer(100, 550, "retest", 50),
                offer(444, 570, score=100),
                offer(445, 660),
                offer(99, 590, score=50),
            ]
        )
        for scenario in ("normal", "both"):
            out = orders(a.sample(frac=1, random_state=78), "joint", scenario)
            self.assertEqual(out.s.tolist(), [100, 445])
            self.assertAlmostEqual(
                out.balance.iloc[-1], 30000 + 2 * (10 - (3.72 if scenario == "normal" else 6.22))
            )

    def test_lock_and_no_preselection(self):
        a = pd.DataFrame(
            [
                offer(100, 105, score=-1),
                offer(100, 145, "sweep", reason="cancel", gross=0),
                offer(800, 930),
            ]
        )
        self.assertEqual(orders(a, "joint", "normal").reason.tolist(), ["cancel"])
        a.loc[1, "slow_reason"] = "gap"
        self.assertEqual(orders(a, "joint", "both").reason.tolist(), ["gap"])

    def test_future_path_and_map(self):
        tape = np.array([[s, 5000, 100, 100, 10, 40] for s in (56100, 56101, 56102, 56105)], float)

        def run(t, maps):
            return prefix(t, t[:, 0], maps, None, 56100, 56101, "sweep", 4999, 5001, 5000, 1, 2)

        before = run(tape[:2], {})
        tape[2:, 1:] = 250
        # Map 1 belongs to the slot at 09:35. It is unavailable at 09:35:01.
        self.assertEqual(before, run(tape, {1: (100,) * 9}))
        self.assertEqual(before["r_new_ctx_opt_present"], 0)
        self.assertEqual(before["trigger_mark"], 5000)
