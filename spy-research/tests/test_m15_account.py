import unittest

import pandas as pd

from quant.m15_account import describe, inputs, route
from tools.m15_calls import describe as path
from tools.m15_loss import attribution

DATE = "2025-01-07"


def offer(s=100, **kw):
    r = dict(
        date=DATE,
        s=s,
        d=1,
        hit_side=1,
        direct_side=0,
        hit_gross=5.0,
        direct_gross=1.0,
        b=2.0,
        visit=99.5,
        level=100.0,
        trigger=s + 20,
        n_entry_s=s + 6,
        n_entry=100.0,
        n_split_s=s + 26,
        n_split=102.0,
        n_split_reason="time",
        z_entry_s=s + 12,
        z_entry=100.0,
        z_split_s=s + 32,
        z_split=102.0,
        z_split_reason="time",
    )
    return dict(r, **kw)


def replay(*events, policy="hit", scenario="normal"):
    return route(pd.DataFrame(events), policy, scenario)


class AccountTests(unittest.TestCase):
    def test_adverse_move_decomposition(self):
        visits = pd.DataFrame([offer(stage=1, mark=97.75, n_split=97.25)])
        ledger = route(visits, "hit", "normal")
        score = visits[["date", "s", "d", "b"]].assign(q_result="reject")
        split = attribution(ledger, score, visits)["normal"]
        self.assertEqual(
            split["rejects"]["over"],
            dict(entry_move=2.5, through_barrier=1.25, exit_move=2.5, excess=6.25),
        )
        with self.assertRaises(ValueError):
            attribution(ledger.assign(net=0), score, visits)

    def test_no_opportunities(self):
        log = replay(offer(), policy="direct")
        out = describe(log, [DATE])
        self.assertEqual(
            (out["n"], out["ending"], out["activity"]["hist"]), (0, 30000, [1, 0, 0, 0, 0])
        )
        self.assertFalse(out["activity"]["pass"])

    def test_committed_same_mark(self):
        r = offer(trigger=104, n_split_s=106, n_split=100.0)
        q = replay(r, offer(105), offer(106))
        self.assertEqual(q.status.tolist(), ["sent", "occupied", "sent"])
        self.assertEqual(q.net.iloc[0], -3.72)
        alternative = replay(r, offer(105), offer(106), policy="hit_cancel")
        self.assertEqual(alternative.reason.iloc[0], "cancel")
        self.assertEqual(alternative.status.tolist(), ["sent", "occupied", "sent"])
        self.assertEqual(alternative.balance.iloc[-1], 30006.28)

    def test_halt_only_after_gap(self):
        q = replay(offer(n_split_reason="gap"), offer(115), offer(126), offer(date="2025-01-08"))
        self.assertEqual(q.status.tolist(), ["sent", "occupied", "halt", "sent"])

    def test_path_is_unknown(self):
        q = replay(offer(n_split_reason="unresolved", n_split=None), offer(200))
        self.assertEqual(q.status.tolist(), ["sent", "halt"])
        self.assertEqual(describe(q, [DATE])["unresolved"], 1)

    def test_priority_and_loss_overshoot(self):
        q = replay(
            offer(), offer(d=-1, hit_gross=6.0, hit_side=-1, b=10, n_split=165.0), offer(126)
        )
        self.assertEqual(q.status.tolist(), ["sent", "occupied", "loss_budget"])
        self.assertEqual(q.risk.iloc[0], 56.22)
        self.assertEqual(describe(q, [DATE])["beyond_reserve"], 1)
        self.assertEqual(q.net.iloc[0], -328.72)

    def test_same_signal_higher_cost(self):
        self.assertEqual(replay(offer(), scenario="stress").net.item(), 3.78)
        self.assertEqual(replay(offer(b=24)).status.item(), "loss_budget")

    def test_no_skipping_a_visit(self):
        a = offer(stage=1, visit_s=100, excursion=4)
        keys = [
            "date",
            "s",
            "d",
            "stage",
            "visit_s",
            "hit_side",
            "hit_gross",
            "direct_side",
            "direct_gross",
            "b",
        ]
        predictions = pd.DataFrame([{k: a.pop(k) if k not in keys[:5] else a[k] for k in keys}])
        visits = pd.DataFrame([a])
        self.assertEqual(len(inputs(visits, predictions, [DATE])), 1)
        with self.assertRaises(ValueError):
            inputs(visits, predictions.iloc[:0], [DATE])
        with self.assertRaises(ValueError):
            inputs(visits, predictions.assign(hit_side=0), [DATE])

    def test_exclude_publication_bar(self):
        bars = {m: (100, 101, 99, 100) for m in range(570, 960)}
        bars[600] = (101, 103, 100, 101)
        q = path(bars, 601, [102])["levels"]["102"]
        self.assertIsNone(q["first"])
        self.assertEqual(q["regular_first"], "10:00")
