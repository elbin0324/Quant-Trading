"""Check entry rejection categories, paid-for capacity and the opening bound."""

import json
import unittest
from datetime import date, timedelta
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "threadpoolctl"))
if RESEARCH:
    import pandas as pd

    from quant import m27_gate as gate
    from quant import m27_learn as model


def _state(sign):
    return (float(sign),) + (0.0,) * (len(model.ENTRY) - 1)


def _case():
    samples = []
    for i in range(100):
        day = (date(2020, 1, 1) + timedelta(days=i)).isoformat()
        for sign in (-1, 1):
            v = 60 * sign
            samples.append(
                model.Sample(day, 55800, "entry", _state(sign), 1, 1, 1, 12, 0, "entry", v, v, v)
            )
    ledger, fits, features = [], {}, {}
    for policy in ("joint", "local"):
        actor = model.fit(samples, joint=policy == "joint")
        fits[policy] = {"2021": actor.export()}
        for i, status in enumerate(("wait", "sent", "occupied", "sent", "floor")):
            day, s = ("2021-01-04" if i < 4 else "2021-01-05"), 55800 + 60 * i
            x = _state(-1 if i == 0 else 1)
            features[day, s, 0, 0] = x
            pnl, limit = (-27000, 1) if i == 3 else (0, 3)
            side, q, direct, delta = actor.propose_details(x, 1, 12, pnl, limit)
            if status in ("occupied", "floor"):
                side, q, direct, delta = 0, 0, None, None
            ledger.append(
                dict(
                    date=day,
                    s=s,
                    status=status,
                    side=side,
                    qty=q,
                    limit=limit,
                    d=1,
                    r=12,
                    headroom_cents=30000 + pnl if status != "floor" else 0,
                    pnl_cents=pnl,
                    entry_direct=direct,
                    entry_advantage=delta,
                    policy=policy,
                    funding="continuous",
                    delay=6,
                )
            )
    return pd.DataFrame(ledger), fits, features


@unittest.skipUnless(RESEARCH, "research dependencies")
class Gate(unittest.TestCase):
    def test_same_action_and_positive_tie_order(self):
        a = (1, 1, 3, 0)
        b = (-1, 1, 0, 2)
        self.assertEqual(gate._decision([])[0], "neither")
        self.assertEqual(gate._decision([a])[0], "direct_only")
        self.assertEqual(gate._decision([b])[0], "utility_only")
        self.assertEqual(gate._decision([a, b])[0], "different_actions")
        winner = (1, 1, 3, 1)
        self.assertEqual(gate._decision([a, b, winner, (-1, 2, 9, 1)]), ("sent", winner))
        with self.assertRaises(ValueError):
            gate._decision([(1, 1, float("nan"), 3)])

    def test_opening_bound_can_include_blocked_clocks_and_dates(self):
        rows, fits, features = _case()
        result = gate.audit(rows[::-1], fits, features)
        json.dumps(result, allow_nan=False)
        for key in ("joint", "local"):
            r = result[key]
            self.assertEqual((r["clocks"], r["eligible"], r["sent"]), (5, 3, 2))
            self.assertEqual((r["opening"]["both_dates"], r["sent_dates"]), (2, 1))
            self.assertEqual(r["opening"]["remaining_clocks"], 4)
            self.assertEqual(r["sizes"], {"1": 1, "2": 0, "3": 1})

    def test_reject_changed_admissions_forecasts_or_population(self):
        rows, fits, features = _case()
        for key, replacement in (
            ("entry_advantage", 100),
            ("side", 0),
            ("qty", 0),
            ("limit", 1),
            ("status", "wait"),
        ):
            altered = rows.copy()
            altered.loc[1, key] = replacement
            with self.assertRaises(ValueError):
                gate.audit(altered, fits, features)
        with self.assertRaises(ValueError):
            gate.audit(rows.iloc[1:], fits, features)
