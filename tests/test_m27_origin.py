"""Exercise the V24 re-admission attribution independently of any new trading rule."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import pandas as pd

    from quant.m27_origin import FEES, START, _bridge, _match, _route, audit

HOME = Path(__file__).resolve().parents[1] / "artifacts" / "model24"


def event(s, *, day="2024-05-03", hold=3, close=None, release=None, gap=False, r=12):
    return dict(
        date=day,
        s=s,
        delay=6,
        r=r,
        entry_gap=False,
        eligible=True,
        flatten=close is not None,
        trail_gap=gap,
        flat_gap=False,
        trail_exit_s=s + 120 if release is None else release,
        flat_exit_s=s + 66,
        hold_net=hold,
        learned_net=hold if close is None else close,
    )


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Routing(unittest.TestCase):
    def test_new_trade_can_block_a_later_trade_with_a_different_exit_value(self):
        a = pd.DataFrame(
            [
                event(100, hold=-497, close=3),
                event(165),
                event(166, hold=-247, release=310),
                event(220, hold=-622, close=-122),
            ]
        )
        h = _route(a, learned=False)
        m = _route(a, learned=True)
        self.assertEqual(h.status.tolist(), ["sent", "occupied", "occupied", "sent"])
        self.assertEqual(m.status.tolist(), ["sent", "occupied", "sent", "occupied"])
        report = _bridge(a, h, m, 1, FEES[6])
        self.assertEqual(report["frozen"]["improvement_cents"], 1000)
        self.assertEqual(report["added"]["by_status"]["occupied"]["net_cents"], -247)
        self.assertEqual(report["displaced"]["net_cents"], -122)
        self.assertEqual(report["displaced"]["original_hold_net_cents"], -622)
        self.assertEqual(report["rerouting_cents"], -125)
        self.assertEqual(report["delta_cents"], 875)

    def test_floor_differs_from_busy_and_from_loss_budget(self):
        a = pd.DataFrame(
            [
                event(100, hold=-999_997, close=-497),
                event(110),
                event(300, day="2024-05-06", r=100),
                event(500, day="2024-05-06"),
            ]
        )
        h = _route(a, learned=False)
        m = _route(a, learned=True)
        fresh = _route(a, learned=False, fresh=True)
        self.assertEqual(h.status.tolist(), ["sent", "occupied", "floor", "floor"])
        self.assertEqual(m.status.tolist(), ["sent", "occupied", "loss_budget", "sent"])
        self.assertEqual(fresh.status.tolist(), m.status.tolist())
        self.assertEqual(fresh.balance_cents.iloc[-1], START + 3)
        report = _bridge(a, h, m, 2, FEES[6])
        self.assertEqual(report["added"]["by_status"]["floor"]["n"], 1)

    def test_release_precedes_halt_and_daily_allowance_survives_reset(self):
        day = "2024-05-06"
        a = pd.DataFrame(
            [
                event(100, gap=True),
                event(110),
                event(220),
                event(100, day=day, hold=-28_747),
                event(220, day=day),
            ]
        )
        for fresh in (True, False):
            x = _route(a, learned=True, fresh=fresh)
            self.assertEqual(x.status.tolist(), ["sent", "occupied", "halt", "sent", "loss_budget"])
            for field, bad in (("release_s", 199), ("status", "floor"), ("net_cents", 4)):
                y = x.copy()
                y.loc[0, field] = bad
                with self.assertRaisesRegex(ValueError, field):
                    _match(x, y, "tamper")


@unittest.skipUnless(HAS_RESEARCH and (HOME / "stats.json").exists(), "requires V24 release")
class HistoricalComparison(unittest.TestCase):
    def test_continuous_restarts_and_common_cutoffs(self):
        result = audit(HOME)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["dates"], 1482)
        slow, base = (result["scenarios"][str(z)] for z in (12, 6))
        six, twelve = base["continuous"], slow["continuous"]
        self.assertEqual((six["delta_cents"], twelve["delta_cents"]), (-424, 459))
        for key, count, cents in (("floor", 380, -116360), ("occupied", 62, -20814)):
            cohort = six["added"]["by_status"][key]
            self.assertEqual((cohort["n"], cohort["net_cents"]), (count, cents))
        self.assertEqual(twelve["added"]["by_status"]["occupied"]["net_cents"], -28892)
        self.assertEqual(twelve["displaced"]["by_status"]["floor"]["net_cents"], -6101)
        self.assertEqual(base["pre_floor"], base["pair_pre_floor"])
        self.assertEqual(base["by_year"]["2025"]["added"]["floor"]["n"], 220)
        self.assertEqual(base["by_year"]["2026"]["added"]["floor"]["n"], 160)
        self.assertEqual(slow["pair_cutoff_exclusive"], "2023-11-14")
        self.assertEqual(slow["pair_pre_floor"]["dates"], 718)
        self.assertEqual(slow["pair_pre_floor"]["delta_cents"], -11892)
        for run, diff, extra, early in ((base, -8477, 91, 113061), (slow, 13945, 65, -12520)):
            fresh = run["fresh_session"]
            self.assertEqual(fresh["delta_cents"], diff)
            self.assertEqual(fresh["added"]["by_status"]["occupied"]["n"], extra)
            self.assertEqual(fresh["displaced"]["n"], 0)
            self.assertEqual(run["pre_floor"]["delta_cents"], early)
            annual = run["by_year"].values()
            self.assertEqual(
                sum(y["delta_cents"] for y in annual), run["continuous"]["delta_cents"]
            )
