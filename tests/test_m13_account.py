import unittest

import numpy as np
import pandas as pd

from quant import m13_account as a


def offer(t, *, date="2023-01-03", edge=0.1, side=1, reason="time", end=None, gross=5):
    r = dict(
        date=date,
        s=t - 20,
        d=1,
        stage=1,
        trigger=t,
        pts=8,
        edge_r=edge,
        rule=-1,
        score=-0.3,
        best_side=side,
        v13_side=side,
    )
    for p, fee in (("n_", 3.72), ("z_", 6.22)):
        r[p + "entry_s"] = t + 6
        r[p + "entry"] = 4500
        for name, m in (("long", 1), ("short", -1)):
            value = m * gross
            net = round(value - fee, 2)
            if reason == "cancel":
                value = net = 0
            if reason == "unresolved":
                value = net = np.nan
            result = dict(
                exit_s=end or t + 600,
                exit=4501,
                reason=reason,
                net=net,
                gross=value,
                low=min(0, value),
                high=max(0, value),
                intra_drawdown=-min(0, value),
            )
            for k, v in result.items():
                r[p + name + "_" + k] = v
    return r


class TestParticipation(unittest.TestCase):
    def test_multiple_and_idle(self):
        q = pd.DataFrame([offer(1000 + 600 * k) for k in range(7)])
        book = a.route(q, "model", "normal")
        self.assertEqual(len(book), 7)
        self.assertEqual(a.activity(book, ["2023-01-03", "2023-01-04"])["hist"], [1, 0, 0, 0, 1])
        self.assertEqual(len(a.route(q, "economic", "normal")), 0)

    def test_median_can_hide_busy_days(self):
        days = ["2023-01-03", "2023-01-04", "2023-01-05"]
        book = pd.DataFrame([dict(date=days[0], reason="time") for _ in range(6)])
        summary = a.activity(book, days)
        self.assertEqual(summary["hist"], [2, 0, 0, 0, 1])
        self.assertFalse(summary["pass"])

    def test_prior_sessions_only(self):
        dates = [str(k) for k in range(100, 166)]
        p = pd.DataFrame({"date": [dates[0], dates[61], dates[63]], "edge_r": [9, 2, 5]})
        before = a.thresholds(p, dates, 1)
        p.loc[2, "edge_r"] = 5000
        updated = a.thresholds(p, dates, 1)
        self.assertEqual(before[dates[63]], 9)
        self.assertEqual(before[dates[64]], 5)
        self.assertEqual(before[dates[63]], updated[dates[63]])
        self.assertEqual(updated[dates[64]], 5000)
        self.assertNotIn(dates[0], before)

    def test_calibration_is_blind_to_dollars(self):
        rows = pd.DataFrame([offer(2000 + i * 610, edge=(i + 1) / 10) for i in range(8)])
        dates = ["2023-01-03", "2023-01-04"]
        out = a.calibrate(rows, dates)
        self.assertEqual(out["total"], 3)
        self.assertEqual(out["outside"], 1)
        self.assertEqual(out["n"], 8)
        self.assertEqual(out["k"], 50 + 1)
        other = a.calibrate(rows.assign(n_long_net=9999, n_short_net=-9999), dates)
        self.assertEqual(out, other)

    def test_calibration_counts_execution_and_release(self):
        q = pd.DataFrame(
            [offer(1000, reason="cancel"), offer(1001), offer(1600, reason="gap"), offer(4000)]
        )
        self.assertEqual(a.calibrate(q, ["2023-01-03"])["total"], 1)

    def test_threshold_equality_and_collision(self):
        t = 3000
        frame = pd.DataFrame(
            [offer(t), dict(offer(t, edge=0.3), s=t - 80), offer(t + 700, edge=0.05)]
        )
        gated = a.gate(frame, {"2023-01-03": 0.1})
        self.assertEqual(gated.v13_side.tolist(), [1, 1, 0])
        book = a.route(gated, "model", "normal")
        self.assertEqual(book.s.tolist(), [t - 80])
        self.assertEqual(a.route(gated, "rule", "normal").side.tolist(), [-1])
        self.assertEqual(a.route(gated, "inverse", "normal").side.tolist(), [1])

    def test_gaps_and_ledger_release(self):
        for reason, count in [("cancel", 2), ("gap", 1), ("unresolved", 1), ("time", 2)]:
            q = pd.DataFrame([offer(1500, reason=reason), offer(2099), offer(2100)])
            log = []
            b = a.route(q, "model", "normal", log=log)
            self.assertEqual(len(b), count)
            self.assertEqual(log[1]["status"], "occupied" if count == 2 else "halt")

    def test_budget_and_shadow(self):
        q = pd.DataFrame([offer(1000, gross=-265), offer(1600), offer(2200, date="2023-01-04")])
        self.assertEqual(len(a.route(q, "model", "normal")), 2)
        self.assertEqual(len(a.route(q, "shadow", "normal")), 3)
        q = pd.DataFrame([offer(1000, gross=-9970), offer(1600, date="2024-01-02")])
        self.assertEqual(len(a.route(q, "model", "both")), 1)
        self.assertEqual(len(a.route(q, "shadow", "both")), 2)

    def test_retest_independent(self):
        q = pd.DataFrame([dict(offer(1100, side=0), s=1000), dict(offer(1500), s=1000, stage=2)])
        self.assertEqual(a.route(q, "model", "normal").stage.tolist(), [2])
