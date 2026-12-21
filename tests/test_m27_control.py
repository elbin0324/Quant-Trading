"""Synthetic sessions for action comparisons, binding sales and account funding."""

import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import pandas as pd

    from quant.m27_control import examples, simulate, verify_anchor, verify_funding
    from quant.m27_learn import ENTRY, REVIEW, fit
    from quant.m27_paths import Outcome


A, B, C = "2021-01-04", "2021-01-05", "2021-01-06"


def events(*rows):
    return pd.DataFrame(rows, columns=["date", "s", "phase", "d", "r"])


def sale(release, ticks, q=1, *, touch=None, halt=False, delay=6):
    gross = ticks * 125
    net = gross - q * {6: 372, 12: 622}[delay]
    low, high = max(0, -net), max(0, net)
    return Outcome(net, gross, release, halt, low, high, low, touch)


def training():
    e = events(
        (A, 100, "sweep", 1, 12),
        (A, 150, "sweep", -1, 12),
        (A, 170, "response", 1, 12),
        (A, 300, "sweep", 1, 12),
    )
    paths, states = {}, {}
    for t in e.itertuples():
        states[A, t.s, 0, 0] = (t.s / 100,) + (0,) * (len(ENTRY) - 1)
    for side in (1, -1):
        states[A, 100, 6, side] = (side,) + (0,) * (len(REVIEW) - 1)
        for q in (1, 2, 3):
            for mode, (at, ticks) in {
                "trail": (220, 8 * q),
                "flat": (120, 4 * q),
                "static": (130, 2 * q),
                "split": (220, 4 + 8 * (q - 1)),
            }.items():
                if mode == "split" and q == 1:
                    continue
                paths[A, 100, 6, side, q, mode] = sale(at, ticks, q, touch=110)
            for s, at, ticks in ((150, 161, 20), (170, 215, -10), (300, 320, 10)):
                paths[A, s, 6, side, q, "trail"] = sale(at, ticks * q, q)
    return e, paths, states


def contrast(rows, s, mode="entry", prior=0, qty=1, side=1):
    (row,) = [a for a in rows if (a.s, a.mode, a.pnl, a.qty, a.side) == (s, mode, prior, qty, side)]
    return row


def u(x):
    return x - min(0, x) ** 2 / 600


class Recorder:
    def __init__(self, chosen="trail"):
        self.chosen = chosen
        self.calls = []

    def propose(self, x, d, r, pnl, limit):
        self.calls.append(("entry", x, d, r, pnl, limit))
        return -d, limit

    def manage(self, x, d, side, qty, r, pnl):
        self.calls.append(("review", x, d, side, qty, r, pnl))
        return self.chosen


@unittest.skipUnless(RESEARCH, "research extra")
class TestRollout(unittest.TestCase):
    def test_all_clocks_and_paired_suffix(self):
        e, paths, states = training()
        rows = examples(e.iloc[::-1], paths, states, None)
        self.assertEqual(len(rows), 4 * 2 * 2 * 3 + 2 * 2 * (2 + 3 + 3))
        entry = contrast(rows, 100)
        self.assertEqual(entry.x, states[A, 100, 0, 0])
        self.assertAlmostEqual(entry.direct, 6.28)
        self.assertAlmostEqual(entry.local, 6.28)
        # Waiting admits the next $21.28 sweep. Both branches take the last one.
        self.assertAlmostEqual(entry.joint, -15)
        review = contrast(rows, 100, "trail")
        self.assertEqual(review.x, states[A, 100, 6, 1])
        self.assertAlmostEqual(review.direct, 5)
        self.assertAlmostEqual(review.local, 5)
        self.assertAlmostEqual(review.joint, -16.28)
        self.assertAlmostEqual(contrast(rows, 100, "split", qty=3).direct, 10)
        self.assertAlmostEqual(contrast(rows, 300).joint, 8.78)
        self.assertEqual(contrast(rows, 170).stage, "entry")
        # A nonlinear terminal objective values identical later gains differently.
        stressed = contrast(rows, 100, prior=-15000)
        self.assertAlmostEqual(stressed.local, u(-150 + 6.28) - u(-150))
        self.assertAlmostEqual(stressed.joint, u(-150 + 6.28 + 8.78) - u(-150 + 21.28 + 8.78))

    def test_same_frozen_actor_manages_both_interventions(self):
        e, paths, states = training()
        actor = Recorder("flat")
        rows = examples(e, paths, states, actor)
        first = contrast(rows, 100)
        self.assertAlmostEqual(first.direct, 1.28)
        self.assertAlmostEqual(first.joint, 1.28)
        self.assertIn(("review", states[A, 100, 6, -1], 1, -1, 3, 12, -15000), actor.calls)
        # A different hypothetical suffix changes the label only. In particular
        # no future price, response or maximum favorable move enters entry x.
        paths[A, 150, 6, 1, 3, "trail"] = sale(161, 100, 3)
        other = examples(e, paths, states, actor)
        self.assertEqual(first[:-3], contrast(other, 100)[:-3])
        self.assertNotEqual(contrast(rows, 100, "trail").joint, contrast(other, 100, "trail").joint)

    def test_budget_rechecked_after_branch_and_halt_ends_suffix(self):
        e, paths, states = training()
        e = e.loc[e.s.isin((150, 300))].copy()
        e.loc[e.s.eq(300), "r"] = 20
        paths[A, 150, 6, -1, 1, "trail"] = sale(161, -100)
        rows = examples(e, paths, states, None)
        loss = contrast(rows, 150, prior=-15000, side=-1)
        self.assertAlmostEqual(loss.direct, -128.72)
        self.assertAlmostEqual(loss.joint, u(-150 - 128.72) - u(-150 + 8.78))
        funded = contrast(rows, 150, side=-1)
        self.assertAlmostEqual(funded.joint, u(-128.72 + 8.78) - u(8.78))
        paths[A, 150, 6, -1, 1, "trail"] = sale(161, -100, halt=True)
        halted = contrast(examples(e, paths, states, None), 150, side=-1)
        self.assertAlmostEqual(halted.joint, u(-128.72) - u(8.78))

    def test_estimator_integration_and_year_boundary(self):
        e, paths, states = training()
        rows = examples(e, paths, states, None)
        joint = fit(rows)
        replay = examples(e, paths, states, joint)
        self.assertEqual([r[:-3] for r in rows], [r[:-3] for r in replay])
        changed = e.copy()
        changed.loc[3, "date"] = "2022-01-03"
        with self.assertRaises(ValueError):
            examples(changed, paths, states, None)
        with self.assertRaises(ValueError):
            examples(pd.concat([e, e.iloc[:1]]), paths, states, None)


@unittest.skipUnless(RESEARCH, "research extra")
class TestFunding(unittest.TestCase):
    def test_occupied_partial_and_gap_priority(self):
        actor = Recorder("split")
        e = events(
            (A, 100, "sweep", 1, 12),
            (A, 130, "response", 1, 12),
            (A, 180, "sweep", -1, 12),
            (A, 240, "response", -1, 12),
            (A, 300, "sweep", -1, 12),
        )
        # No states or prices exist for the blocked clocks.
        states = {(A, 100, 0, 0): (1,), (A, 100, 6, -1): (2,), (A, 180, 0, 0): (3,)}
        paths = {
            (A, 100, 6, -1, 3, "trail"): sale(180, 18, 3, touch=110),
            (A, 100, 6, -1, 3, "split"): sale(180, 16, 3, touch=110),
            (A, 180, 6, 1, 3, "trail"): sale(250, -10, 3, halt=True),
        }
        orders, daily = simulate(e, paths, states, [A], {"2021": actor}, 6)
        self.assertEqual(orders.status.tolist(), ["sent", "occupied", "sent", "occupied", "halt"])
        self.assertEqual(orders.qty.tolist(), [3, 0, 3, 0, 0])
        self.assertEqual(orders["mode"].dropna().tolist(), ["split", "trail"])
        self.assertEqual(orders.review_s.dropna().tolist(), [110])
        self.assertTrue(
            orders.loc[[1, 3], ["pnl_cents", "headroom_cents", "gap"]].isna().all().all()
        )
        self.assertEqual(
            actor.calls,
            [
                ("entry", (1,), 1, 12, 0, 3),
                ("review", (2,), 1, -1, 3, 12, 0),
                ("entry", (3,), -1, 12, 884, 3),
            ],
        )
        self.assertEqual(daily.n.iat[0], 2)
        self.assertEqual(daily.contracts.iat[0], 6)
        self.assertEqual(daily.net_cents.iat[0], 6 * 125 - 6 * 372)

    def test_carry_floor_loss_and_reset_including_idle_date(self):
        e = events(
            (A, 100, "sweep", 1, 12),
            (A, 130, "sweep", -1, 12),
            (B, 100, "sweep", -1, 12),
        )
        p = {
            (A, 100, 6, 1, 1, "trail"): sale(110, -400),
            (B, 100, 6, -1, 1, "trail"): sale(110, 10),
        }
        first, _ = simulate(e, p, {}, [A, B], None, 6)
        self.assertEqual(first.status.tolist(), ["sent", "loss_budget", "sent"])
        p[A, 100, 6, 1, 1, "trail"] = sale(110, -7992)
        continuous, cash = simulate(e, p, {}, [A, B, C], None, 6)
        self.assertEqual(continuous.status.tolist(), ["sent", "floor", "floor"])
        self.assertEqual(cash.floor_blocks.tolist(), [1, 1, 0])
        self.assertEqual(cash.over_reserve.tolist(), [1, 0, 0])
        self.assertEqual(cash.balance_cents.tolist(), [2_000_628] * 3)
        self.assertEqual(cash.marked_drawdown_cents.tolist(), [999_372] * 3)
        restarted, days = simulate(e, p, {}, [A, B, C], None, 6, reset=True)
        self.assertEqual(restarted.status.tolist(), ["sent", "floor", "sent"])
        self.assertEqual(days.balance_cents.tolist(), [2_000_628, 3_000_878, 3_000_000])
        self.assertEqual(days.marked_drawdown_cents.tolist(), [999_372, 0, 0])

    def test_risk_includes_fees_and_delay(self):
        e = events((A, 100, "sweep", 1, 93))
        p = {
            (A, 100, 6, -1, 1, "trail"): sale(130, 4),
            (A, 100, 6, -1, 2, "trail"): sale(130, 8, 2),
        }
        args = e, p, {(A, 100, 0, 0): (1,)}, [A], {"2021": Recorder()}
        first, _ = simulate(*args, 6)
        wide, _ = simulate(*args, 6, cap=24000)
        slow, _ = simulate(*args, 12)
        self.assertEqual(first.risk_cents.iat[0], 11_997)
        self.assertEqual(wide.risk_cents.iat[0], 23_994)
        self.assertEqual(slow.status.iat[0], "loss_budget")
        self.assertEqual(slow["limit"].iat[0], 0)

    def test_abstention_never_opens_a_path_and_missing_price_fails(self):
        e = events((A, 100, "sweep", 1, 12), (A, 160, "response", 1, 12))
        states = {(A, s, 0, 0): (0,) * len(ENTRY) for s in (100, 160)}
        orders, _ = simulate(e, {}, states, [A], {"2021": fit([])}, 12)
        self.assertEqual(orders.status.tolist(), ["wait", "wait"])
        self.assertEqual(orders.entry_advantage.tolist(), [0.0, 0.0])
        key = A, 100, 6, 1, 1, "trail"
        good = sale(125, 10)
        for bad in (good._replace(net=None), good._replace(gross=100), good._replace(release=101)):
            with self.assertRaises(ValueError):
                simulate(e, {key: bad}, {}, [A], None, 6)
        with self.assertRaises(ValueError):
            simulate(e, {key: good}, {}, [B, A], None, 6)
        with self.assertRaises(ValueError):
            simulate(e, {key: good}, {}, [A, A], None, 6)

    def test_anchor_reconciliation_catches_changed_sweep(self):
        e = events((A, 100, "sweep", 1, 12), (A, 160, "response", 1, 12))
        runs = []
        for delay in (6, 12):
            p = {(A, 100, delay, 1, 1, "trail"): sale(130, 10, delay=delay)}
            pair = simulate(e, p, {}, [A], None, delay)
            runs.append(
                [r.assign(policy="anchor", funding="continuous", delay=delay) for r in pair]
            )
        ledger, daily = [pd.concat(t, ignore_index=True) for t in zip(*runs)]
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "model24"
            base.mkdir()
            for name, frame in (("ledger", ledger[ledger.phase.eq("sweep")]), ("daily", daily)):
                earlier = frame.rename(
                    columns={
                        "delay": "scenario",
                        "release": "release_s",
                        "max_adverse_cents": "mae_cents",
                        "max_favorable_cents": "mfe_cents",
                    }
                )
                earlier.assign(policy="full_dynamic").to_csv(
                    base / f"hold_{name}.csv.gz", index=False
                )
            self.assertTrue(verify_anchor(ledger, daily, folder))
            ledger.loc[0, "net_cents"] += 125
            with self.assertRaises(ValueError):
                verify_anchor(ledger, daily, folder)

    def test_independent_budget_audit(self):
        e = events(
            (A, 100, "sweep", 1, 12),
            (A, 115, "sweep", -1, 12),
            (A, 150, "sweep", -1, 12),
        )
        p = {
            (A, 100, 6, 1, 1, "trail"): sale(150, 2),
            (A, 150, 6, -1, 1, "trail"): sale(165, -8),
        }
        first = simulate(e, p, {}, [A], None, 6)
        ledger, daily = [
            pd.concat(
                [
                    r.assign(funding=funding, policy="anchor", delay=6)
                    for funding in ("continuous", "reset")
                ],
                ignore_index=True,
            )
            for r in first
        ]
        self.assertTrue(verify_funding(ledger, daily))
        for i, k, value in (
            (0, "risk_cents", 1),
            (1, "status", "wait"),
            (1, "pnl_cents", -122),
            (2, "limit", 2),
            (2, "headroom_cents", 30_000),
            (5, "side", 1),
        ):
            changed = ledger.copy()
            changed.loc[i, k] = value
            with self.assertRaises(ValueError):
                verify_funding(changed, daily)


if __name__ == "__main__":
    unittest.main()
