"""Check observed adverse ticks, one round trip, idle dates and daily budgets."""

import unittest
from importlib.util import find_spec

from quant import m18_risk as risk

DAYS = ["2026-03-23", "2026-03-24"]


def order(s, d, delay, mae, terminal):
    row = dict(
        date=DAYS[0],
        s=s,
        d=d,
        delay=delay,
        selected=1,
        entry_s=s + delay,
        entry_ticks=0,
        early_s=s + 20,
        early_ticks=d,
        early_gross=1.25,
        early_reason="time",
        fixed_s=s + 600,
        fixed_ticks=d * terminal,
        fixed_gross=1.25 * terminal,
        fixed_reason="time",
    )
    tape = {
        s: (20000, None),
        s + delay: (20000, None),
        s + 20: (20000 + d, None),
        s + 27: (20000 - d * mae, None),
        s + 38: (20000 - d * mae, None),
        s + 600: (20000 + d * terminal, None),
    }
    return row, risk.measure(row, tape)


def panel():
    observations = [
        order(*args[:2], delay, *args[2:])
        for args in [(10, 1, 100, -120), (700, -1, 200, 20)]
        for delay in (6, 12)
    ]
    return [row for row, _ in observations], [r for _, r in observations]


class Adverse(unittest.TestCase):
    def test_sign_tie_and_settlement_extreme(self):
        for d in (-1, 1):
            row, r = order(10, d, 6, 90, -100)
            self.assertEqual((r["early_mae_ticks"], r["early_mae_s"]), (0, 16))
            self.assertEqual((r["fixed_mae_ticks"], r["fixed_mae_s"]), (100, 610))
            self.assertEqual((r["early_marks"], r["fixed_marks"]), (2, 5))
            _, r = order(10, d, 6, 90, 100)
            self.assertEqual((r["fixed_mae_ticks"], r["fixed_mae_s"]), (90, 37))

    def test_refuse_unsettled_or_inconsistent_evidence(self):
        h, r = panel()
        risk.validate(DAYS, h, r)
        for wrong in (
            dict(fixed_marks=1),
            dict(fixed_mae_ticks=0),
            dict(early_mae_s=9),
            dict(delay=12),
        ):
            with self.assertRaises(ValueError):
                risk.validate(DAYS, h, [r[0] | wrong, *r[1:]])
        with self.assertRaises(ValueError):
            risk.validate(DAYS, [h[0] | dict(fixed_reason="unresolved"), *h[1:]], r)
        with self.assertRaises(ValueError):
            risk.validate(DAYS, h, r[:-1])


@unittest.skipUnless(find_spec("numpy"), "daily bootstrap uses NumPy")
class Daily(unittest.TestCase):
    def test_recovered_short_and_cumulative_prior_loss(self):
        result = risk.study(DAYS, *panel())["normal"]["selected"]
        v = result["fixed"]
        self.assertEqual((v["over"], v["recovered"], v["recovered_net"]), (2, 1, 21.28))
        self.assertEqual(
            (v["worst_mae"], v["worst_net"], v["over_net"]), (253.72, -153.72, -132.44)
        )
        self.assertEqual(v["partial"], 2)
        self.assertEqual(v["absent"], 2 * (595 - 5))
        self.assertEqual((v["worst_session"], v["sessions_over"]), (407.44, 1))
        self.assertEqual(v["daily"][DAYS[1]], dict(net=0, deficit=0))
        self.assertEqual(v["daily_mean"], -66.22)
        self.assertEqual(v["daily_ci"], [-132.44, 0])
        self.assertEqual(result["delta"]["daily_ci"], [-127.5, 0])

    def test_cost_boundary_and_late_exits(self):
        h, r = zip(*(order(100, 1, delay, 93, 20) for delay in (6, 12)), strict=True)
        result = risk.study(DAYS, h, r)
        self.assertEqual(result["normal"]["all"]["fixed"]["over"], 0)
        self.assertEqual(result["stress"]["all"]["fixed"]["over"], 1)
        holds, risks = panel()
        holds[0]["fixed_s"] = 710
        risks[0]["fixed_mae_s"] = 710
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            risk.study(DAYS, holds, risks)
