"""Synthetic joint-leg settlement and continuously funded V21 portfolio checks."""

import json
import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_account as account
    from quant.m21_paths import paths

DAYS = ["2025-12-31", "2026-01-02"]
BASE = 20000
WAVE = {100: 0, 106: 0, 112: 0, 115: 14, 118: 24, 121: 4, 124: 7, 127: -6, 130: 5, 133: 2}


def tape(changes=None, side=1, until=2000):
    changes = WAVE if changes is None else changes
    return np.array(
        [[s, (BASE + side * changes.get(s, (s // 3) % 2)) / 4] for s in range(100, until + 1, 3)]
    )


def data(source=None, clocks=((100, 12),), side=1, trade=True, manage=True):
    source = source if source is not None else {DAYS[0]: tape(side=side)}
    events, panels, scores = [], [], []
    for day, raw in source.items():
        obs = {int(s): int(p * 4) for s, p in raw}
        e = pd.DataFrame([dict(date=day, s=s, d=side, r=r, mark=obs[s]) for s, r in clocks])
        p = paths(day, raw, e)
        events.append(e)
        panels.append(p)
        for s, r in clocks:
            a = dict(date=day, s=s, base_side=side * trade, full_side=side * trade)
            for row in p.loc[p.s.eq(s)].itertuples():
                k = "n" if row.delay == 6 else "z"
                leg = "long" if row.side == 1 else "short"
                a[f"{k}_{leg}_trail"] = int(manage and pd.notna(row.touch_s))
            scores.append(a)
    return pd.concat(events), pd.concat(panels), pd.DataFrame(scores), source.__getitem__


def select(ledger, policy, delay=6):
    return ledger.loc[ledger.policy.eq(policy) & ledger.scenario.eq(delay)].reset_index(drop=True)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Accounts(unittest.TestCase):
    def test_joint_marks_long_and_short(self):
        for side in (-1, 1):
            ledger, daily, books = account.replay(DAYS, *data(side=side))
            json.dumps(books, allow_nan=False)
            self.assertEqual(len(ledger), 22)
            self.assertEqual(len(daily), 44)
            ordinary = select(ledger, "full_split120").iloc[0]
            self.assertEqual(ordinary.qty, 3)
            self.assertEqual(ordinary.early_qty, 1)
            self.assertEqual((ordinary.early_exit_s, ordinary.exit_s), (121, 127))
            self.assertEqual(ordinary.gross_cents, 125 * (4 - 2 * 6))
            self.assertEqual(ordinary.net_cents, -2116)
            self.assertEqual(ordinary.mae_cents, 2116)
            self.assertEqual(ordinary.mfe_cents, 7884)
            self.assertEqual(ordinary.drawdown_cents, 10000)
            self.assertEqual(ordinary.contract_seconds, (121 - 106) + 2 * (127 - 106))
            stress = select(ledger, "full_split120", 12).iloc[0]
            self.assertEqual((stress.early_exit_s, stress.exit_s), (127, 133))
            self.assertEqual(stress.net_cents, 125 * (-6 + 2 * 2) - 3 * 622)
            account_day = select(daily, "full_split120")
            self.assertEqual(account_day.n.tolist(), [1, 0])
            self.assertEqual(account_day.settled_drawdown_cents.tolist(), [2244] * 2)
            self.assertEqual(account_day.marked_drawdown_cents.tolist(), [10000] * 2)
            self.assertEqual(account_day.balance_cents.tolist(), [account.START - 2116] * 2)

    def test_same_clock_priority_and_displaced_orders(self):
        ledger, daily, books = account.replay(DAYS, *data(clocks=((100, 12), (124, 12))))
        a = select(ledger, "full_static")
        b = select(ledger, "full_dynamic")
        self.assertEqual(a.status.tolist(), ["sent", "sent"])
        self.assertEqual(b.status.tolist(), ["sent", "occupied"])
        self.assertTrue(pd.isna(b.balance_cents.iloc[1]))
        self.assertEqual(a.matched_dynamic_cents.iloc[0], b.net_cents.iloc[0])
        d = select(daily, "full_static")
        self.assertEqual(d.matched_dynamic_cents.tolist(), [a.matched_dynamic_cents.sum(), 0])
        effect = books["comparisons"]["full_dynamic_vs_full_static"]["6"]
        self.assertEqual((effect["common"], effect["added"], effect["displaced"]), (1, 0, 1))
        self.assertEqual(effect["management_cents"], -1625)
        self.assertEqual(effect["size_cents"], 0)
        self.assertEqual(effect["displaced_cents"], a.net_cents.iloc[1])
        self.assertEqual(effect["delta_cents"], b.net_cents.sum() - a.net_cents.sum())

    def test_size_cap_and_no_fractional_sales(self):
        for r, q120, q240 in [(32, 2, 3), (60, 1, 3), (94, 0, 1), (190, 0, 0)]:
            ledger, *_ = account.replay(DAYS, *data(clocks=((100, r),)))
            for cap, qty in ((120, q120), (240, q240)):
                x = select(ledger, f"full_split{cap}").iloc[0]
                self.assertEqual(x.qty, qty)
                if qty:
                    self.assertEqual(x.risk_cents, qty * (125 * r + 372))
                    self.assertEqual(x.early_qty, int(qty >= 2))
                else:
                    self.assertEqual(x.status, "loss_budget")

    def test_large_slippage_and_budget_reset(self):
        raw = tape({106: 0, 112: 0, 115: -90, 118: -176, 121: -246, 124: -165, 127: -91, 130: 0})
        ledger, daily, books = account.replay(
            DAYS, *data({DAYS[0]: raw, DAYS[1]: tape()}, ((100, 12), (136, 12)))
        )
        a = select(ledger, "full_static")
        self.assertEqual(a.status.tolist()[:3], ["sent", "loss_budget", "sent"])
        self.assertEqual(a.net_cents.iloc[0], -31122)
        self.assertEqual(a.balance_cents.iloc[2], account.START - 31122 + a.net_cents.iloc[2])
        self.assertEqual(select(daily, "full_static").peak_deficit_cents.iloc[0], 31122)
        book = books["policies"]["full_static"]["6"]
        self.assertEqual((book["days_over_budget"], book["over_reserve"]), (1, 1))

    def test_floor_does_not_reset_after_delayed_losses(self):
        days = pd.bdate_range("2025-01-06", periods=35).strftime("%Y-%m-%d").tolist()
        raw = tape({106: 0, 112: 0, 115: -90, 118: -176, 121: -246, 124: -165, 127: -91, 130: 0})
        ledger, daily, accounts = account.replay(days, *data({day: raw for day in days}))
        row = select(ledger, "full_static")
        self.assertEqual(row.status.tolist(), ["sent"] * 33 + ["floor"] * 2)
        ending = account.START - 33 * 31122
        self.assertLess(ending, account.FLOOR)
        self.assertEqual(select(daily, "full_static").balance_cents.iloc[-1], ending)
        self.assertEqual(accounts["policies"]["full_static"]["6"]["marked_days_below_floor"], 3)

    def test_unknown_partial_locks_across_years(self):
        raw = {DAYS[0]: tape(until=121), DAYS[1]: tape()}
        ledger, daily, books = account.replay(DAYS, *data(raw))
        a = select(ledger, "full_split120")
        self.assertEqual(a.status.tolist(), ["sent", "locked"])
        self.assertEqual(a.known_net_cents.iloc[0], 128)
        self.assertTrue(a.net_cents.isna().all())
        self.assertTrue(select(daily, "full_split120").n.isna().all())
        self.assertTrue(select(daily, "full_static").matched_dynamic_cents.isna().all())
        self.assertIsNone(books["policies"]["full_split120"]["6"]["ending_cents"])
        self.assertIsNone(books["comparisons"]["full_dynamic_vs_full_static"]["6"]["delta_cents"])
        json.dumps(books, allow_nan=False)

    def test_missing_entry_locks(self):
        raw = {DAYS[0]: tape(until=100)}
        ledger, daily, books = account.replay(DAYS, *data(raw))
        self.assertTrue(ledger.entry.isna().all())
        self.assertTrue(daily.balance_cents.isna().all())
        self.assertFalse(books["policies"]["full_static"]["6"]["complete"])

    def test_interruption_halts_until_next_session(self):
        x = tape()
        x = x[(x[:, 0] < 118) | (x[:, 0] > 130)]
        raw = {DAYS[0]: x, DAYS[1]: tape()}
        ledger, _, _ = account.replay(DAYS, *data(raw, ((100, 12), (157, 12))))
        a = select(ledger, "full_static")
        self.assertEqual(a.status.tolist()[:3], ["sent", "halt", "sent"])
        self.assertEqual(a.reason.iloc[0], "gap")

    def test_stress_manager_uses_its_own_state(self):
        e, p, s, load = data()
        s.z_long_trail = 0
        ledger, _, _ = account.replay(DAYS, e, p, s, load)
        self.assertEqual(select(ledger, "full_dynamic").runner.iloc[0], "trail")
        self.assertEqual(select(ledger, "full_dynamic", 12).runner.iloc[0], "static")

    def test_no_activity(self):
        ledger, daily, books = account.replay(DAYS, *data(trade=False))
        self.assertTrue(ledger.empty)
        self.assertTrue(daily.net_cents.eq(0).all())
        self.assertTrue(select(daily, "full_static").matched_dynamic_cents.eq(0).all())
        self.assertTrue(select(daily, "full_dynamic").matched_dynamic_cents.isna().all())
        self.assertEqual(books["policies"]["full_split240"]["6"]["contracts"], 0)

    def test_reject_misalignment_and_changed_fill(self):
        e, p, s, load = data()
        with self.assertRaises(ValueError):
            account.replay(DAYS, e, p.iloc[1:], s, load)
        with self.assertRaises(ValueError):
            account.replay(DAYS, e, p, pd.concat((s, s)), load)
        p.loc[(p.side == 1) & (p.delay == 6), "static_exit"] += 1
        with self.assertRaises(ValueError):
            account.replay(DAYS, e, p, s, load)
