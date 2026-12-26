"""Cash reconstruction must survive a CSV round trip and reject inconsistent reports."""

import io
import json
import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_reconcile import verify
    from tests.test_m21_account import DAYS, data, tape


def _read(frame):
    return pd.read_csv(io.StringIO(frame.to_csv(index=False)), float_precision="round_trip")


def fixture(**kwargs):
    e, p, s, loader = data(**kwargs)
    ledger, daily, books = replay(DAYS, e, p, s, loader)
    return (
        DAYS,
        *map(_read, (e, p, s, ledger, daily)),
        json.loads(json.dumps(books, allow_nan=False)),
    )


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Reconcile(unittest.TestCase):
    def test_portable_evidence(self):
        for options in (
            {},
            dict(side=-1),
            dict(trade=False),
            dict(clocks=((100, 12), (124, 12))),
            dict(source={DAYS[0]: tape(until=121), DAYS[1]: tape()}),
        ):
            verify(*fixture(**options))

    def test_quantity_skip_timing_cost_and_marks(self):
        args = fixture(clocks=((100, 12), (124, 12)))
        ledger = args[4]
        first = (ledger.policy == "full_split120") & (ledger.scenario == 6) & (ledger.s == 100)
        for k, v in [
            ("qty", 1),
            ("cost_cents", 1),
            ("early_exit", 20000),
            ("reason", "gap"),
            ("drawdown_cents", 0),
            ("runner", "static"),
            ("balance_cents", 3000000),
            ("trigger_s", 112),
        ]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                changed = ledger.copy()
                changed.loc[first, k] = v
                verify(*args[:4], changed, *args[5:])
        ledger.loc[ledger.status == "occupied", "status"] = "loss_budget"
        with self.assertRaises(ValueError):
            verify(*args)

    def test_scheduled_days_and_matched_cash(self):
        args = fixture()
        day = args[5]
        with self.assertRaises(ValueError):
            verify(*args[:5], day.iloc[1:], args[-1])
        altered = day.copy()
        altered.loc[altered.policy == "full_static", "matched_dynamic_cents"] += 125
        with self.assertRaises(ValueError):
            verify(*args[:5], altered, args[-1])
        args[-1]["comparisons"]["full_dynamic_vs_full_static"]["6"]["management_cents"] += 1
        with self.assertRaises(ValueError):
            verify(*args)
