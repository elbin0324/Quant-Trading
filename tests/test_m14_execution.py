"""Controlled tests of the adaptive exit, account, and price sensitivity."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m14_account as account
    from quant import m14_execution as adaptive
    from quant.m13_execution import paths
    from tools import m14_exits as exits
    from tools import m14_resolution as resolution

DAY = "2025-01-09"
S = 55800
DAYS = ["2024-12-31", DAY, "2025-01-10"]


def session(decisions, changes=None, duration=7602, step=3, freeze=None):
    t = np.arange(0, duration + 1, step)
    p = 5000 + 0.25 * (t % 2)
    for second, move in (changes or {}).items():
        p[t == second] = 5000 + move
    if freeze is not None:
        p[t >= freeze] = 5000
    raw = np.c_[S + t, p]
    events = []
    for i, (at, sign) in enumerate(decisions):
        events.append(
            dict(
                date=DAY,
                trigger=S + at,
                s=S + at - i - 5,
                stage=1,
                d=1,
                signed_r=sign,
                market_r=0,
                clock_r=0,
                current_atr=1,
                mark=p[t == at][0],
            )
        )
    e = pd.DataFrame(events)
    return account.gate(pd.concat([e, paths(DAY, raw, e)], axis=1)), raw


def books(panel):
    return pd.concat(
        [account.route(panel, "model", s) for s in account.SCENARIOS], ignore_index=True
    )


def files(root, panel, raw):
    ledger = books(panel)
    panel.to_csv(root / "offers.csv.gz", index=False)
    for prefix in ["", "v13-"]:
        ledger.to_csv(root / (prefix + "ledger.csv.gz"), index=False)
    summary = dict(
        days=DAYS,
        v13={k: dict(net=round(b.net.sum(), 2)) for k, b in ledger.groupby("scenario")},
    )
    (root / "summary.json").write_text(json.dumps(summary))
    (root / "m2").mkdir()
    np.save(root / "m2" / (DAY + ".npy"), raw)


@unittest.skipUnless(RESEARCH, "research extra")
class ForecastExit(unittest.TestCase):
    def test_fresh_after_each_fill_and_strongest_simultaneous_signal(self):
        panel, raw = session(
            [(0, 1), (3, -1), (6, -1), (9, -1), (12, -1), (15, -0.2), (15, 1), (18, -1)]
        )
        changes = adaptive.alternatives(panel.iloc[::-1], lambda d: raw)
        first = changes.loc[changes.trigger.eq(S)].set_index("scenario")
        self.assertEqual(first.opposite_s.to_dict(), {"normal": S + 9, "both": S + 18})
        self.assertEqual(first.exit_s.to_dict(), {"normal": S + 15, "both": S + 30})
        result = adaptive.apply(panel, changes.iloc[::-1])
        self.assertEqual(result.iloc[0].n_long_reason, "opposite")
        self.assertEqual(panel.iloc[0].n_long_reason, "time")
        self.assertEqual(result.iloc[0].n_short_reason, "time")

    def test_live_stop_delay_and_precedence(self):
        for move_time, expected in [(57, "stop"), (60, "stop"), (63, "stop"), (64, "opposite")]:
            panel, raw = session([(0, 1), (60, -1)], {move_time: -8, 66: -10}, step=1)
            changes = adaptive.alternatives(panel, lambda d: raw)
            order = adaptive.apply(panel, changes).iloc[0]
            self.assertEqual(order.n_long_reason, expected)
            self.assertEqual(order.n_long_stop_s, S + move_time)
            self.assertEqual(order.z_long_reason, "stop")
            if expected == "opposite":
                self.assertEqual(order.n_long_gross, -50)
                self.assertEqual(order.n_long_low, -50)

    def test_deadline_gap_cancel_and_unresolved(self):
        for panel, tape, reason in [
            (*session([(0, 1), (7194, -1)], duration=7200), "time"),
            (*session([(0, 1), (60, -1)], {63: 30}), "gap"),
            (*session([(0, 1), (60, -1)], duration=63), "unresolved"),
            (*session([(0, 1), (3, -1)], duration=3), "cancel"),
            (*session([(0, 1), (60, -0.01)]), "time"),
        ]:
            changes = adaptive.alternatives(panel, lambda day: tape)
            self.assertTrue(changes.empty)
            self.assertEqual(adaptive.apply(panel, changes).iloc[0].n_long_reason, reason)

    def test_new_entry_only_on_fresh_signal_and_no_future_marks_required(self):
        panel, raw = session([(0, -1), (60, 1), (75, -1)], {66: -5, 72: 1})
        changes = adaptive.alternatives(panel, lambda d: raw)
        early, tape = session([(0, -1), (60, 1)], {66: -5, 72: 1}, duration=72)
        prefix = adaptive.alternatives(early, lambda d: tape)
        pd.testing.assert_frame_equal(changes.loc[changes.trigger.eq(S)], prefix)
        self.assertEqual(early.iloc[0].n_short_reason, "unresolved")
        self.assertEqual(adaptive.apply(early, prefix).iloc[0].n_short_net, 21.28)
        book = books(panel)
        report, revised = exits.study(panel, book, book, changes, DAYS)
        for scenario, delay in [("normal", 6), ("both", 12)]:
            a = revised.loc[revised.scenario.eq(scenario)]
            self.assertEqual(a.trigger.tolist(), [S, S + 75])
            self.assertEqual(a.exit_s.iloc[0], S + 60 + delay)
            self.assertEqual(a.reason.tolist(), ["opposite", "time"])
            self.assertEqual(report[scenario]["all"]["adaptive_vs_model"]["added"], 1)
        self.assertEqual(report["normal"]["all"]["adaptive_matched"]["change"], 25)

    def test_reject_unverifiable_alternatives(self):
        panel, raw = session([(0, 1), (60, -1)])
        changes = adaptive.alternatives(panel, lambda d: raw)
        for bad in (
            changes.iloc[1:],
            pd.concat([changes, changes]),
            changes.assign(high=9999),
            changes.assign(opposite_s=S + 3),
            changes.assign(net=50),
        ):
            with self.assertRaises(ValueError):
                adaptive.apply(panel, bad)
        with self.assertRaises(ValueError):
            adaptive.alternatives(panel.assign(pts=10), lambda d: raw)

    def test_offline_replay_prices_and_cancellations(self):
        for panel, raw in [
            session([(0, 1), (60, -1), (90, 1)], {12: 1, 7200: 2}),
            session([(0, 1)], {9: -8, 12: -12}),
            session([(0, 1)], {9: 30}),
        ]:
            with TemporaryDirectory() as temp:
                root = Path(temp)
                files(root, panel, raw)
                result = exits.write(root, rebuild=True, data=root / "m2")
                self.assertEqual(exits.write(root, data=root / "unused"), result)
                stress = result["stress"]["all"]
                if len(panel) == 3:
                    self.assertEqual(stress["entry_change"], -5)
                    self.assertEqual(stress["fee_change"], -2.5)
                    self.assertEqual(stress["exit_change"], 0)
                elif stress["normal_only"]:
                    self.assertEqual(stress["normal_only"], 1)
                    self.assertEqual(stress["unpaired_change"], -146.28)
                else:
                    self.assertEqual(result["normal"]["all"]["risk"]["excess_loss"], 20)


@unittest.skipUnless(RESEARCH, "research extra")
class FreezeSensitivity(unittest.TestCase):
    def setUp(self):
        self.panel, self.raw = session([(0, 1)], duration=480, freeze=90)
        self.ledger = books(self.panel)
        self.bars = np.array([[S // 60 + i, 5000, 5001, 4999.75, 5000.5, 25] for i in range(5)])

    def test_minute_close_after_stale_and_reproduction_without_bars(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            files(root, self.panel, self.raw)
            (root / "m3bars").mkdir()
            np.save(root / "m3bars" / (DAY + ".npy"), self.bars)
            result = resolution.write(root, rebuild=True, data=root)
            self.assertEqual(result, resolution.write(root, data=root / "unused"))
            self.assertEqual(result["unresolved_orders"], 2)
            self.assertEqual(result["evidence"][0]["stale_s"], S + 270)
            self.assertEqual(result["evidence"][0]["close_s"], S + 300)
            self.assertEqual(result["accounts"]["normal"]["net"], -1.22)
            self.assertEqual(result["accounts"]["both"]["net"], -3.72)
            self.assertEqual(result["endpoints"]["normal"]["low"]["net"], -4.97)
            self.assertTrue(pd.read_csv(root / "ledger.csv.gz").net.isna().all())

    def test_decline_ambiguous_stop_or_missing_minute(self):
        first = self.ledger.iloc[0]
        with self.assertRaises(ValueError):
            resolution.evidence(first, self.raw, self.bars[1:])
        evidence = [resolution.evidence(r, self.raw, self.bars) for r in self.ledger.itertuples()]
        evidence[0]["minimum"] = first.entry - first.pts
        with self.assertRaises(ValueError):
            resolution.study(self.panel, self.ledger, evidence, DAYS)
