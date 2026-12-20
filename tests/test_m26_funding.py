"""V26 overnight funding and the distinction between NQ volume and ES price."""

import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

HAS_RESEARCH = all(find_spec(n) for n in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m25_paths import convert
    from quant.m26_funding import check

DAY, S, MARK = "2026-01-15", 27003, 24000


def setup(*, delta=-1, change=1, long=False, end=7200):
    event = dict(
        date=DAY,
        s=S,
        d=int(delta < 0),
        r=37,
        mark=MARK,
        open_side=int(change < 0),
        open_mark=MARK,
        open_s=76500,
        prev_date="2026-01-14",
        prev_s=80099,
        prev_mark=MARK + change,
        nq_buy=300 + delta,
        nq_sell=300,
        nq_volume=610,
        nq_delta=delta,
        nq_estimated=0,
        nq_minutes=60,
        nq_close=82000,
        nq_mark=82000,
        sum_sq=17 * 25,
    )
    for i in range(18):
        event[f"grid_s_{i:02d}"] = 21600 + 300 * i - 9
        event[f"grid_tick_{i:02d}"] = MARK + (i % 2) * 5
    e = pd.DataFrame([event])
    times = np.arange(0, end + 1, 3)
    offsets = np.where(times == 7200, 11, (times // 3) % 2)
    raw = np.column_stack([S + times, (MARK + offsets) / 4])
    p = paths(DAY, raw, e.assign(d=1), horizon=7200)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "traces.json.gz"
        with gzip.open(file, "wt") as f:
            json.dump([DAY, S, times.tolist(), offsets.tolist()], f)
        timed = convert(e, p, file, horizon=7200)
    signals = e[["date", "s"]].assign(
        full_side=e.d,
        base_side=e.open_side,
        n_long_trail=1,
        n_short_trail=1,
        z_long_trail=1,
        z_short_trail=1,
    )
    chosen = signals.assign(full_side=1, base_side=0) if long else signals
    result = replay([DAY, "2026-01-16"], e, timed, chosen, lambda _: raw, deterministic=True)
    return e, timed, signals, *result


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class OvernightFunding(unittest.TestCase):
    def test_separate_selectors_and_long_comparison(self):
        for delta, move, forced in ((-1, 1, False), (1, -1, False), (0, 0, False), (0, 0, True)):
            args = setup(delta=delta, change=move, long=forced)
            report = check(*args, long=forced)
            json.dumps(report, allow_nan=False)
            q = int(forced or delta < 0)
            self.assertEqual(report["approvals"], q)
            for z, fee in (("6", 372), ("12", 622)):
                arm = report["funded"]["base_static"][z]["annual"]["2026"]
                self.assertEqual(arm["positions"], int(not forced and move < 0))
                cap = report["capacity"][z]["caps"]["120"]
                self.assertEqual(cap["scaled"]["contracts"], 2 * q)
                self.assertEqual(cap["one"]["net_cents"], q * (11 * 125 - fee))
                self.assertEqual(cap["funding_effect_cents"], 0)
            if forced:
                with self.assertRaises(ValueError):
                    check(*args)

    def test_no_unobserved_stream_end_settlement(self):
        report = check(*setup(end=3600))
        self.assertFalse(report["funded"]["full_static"]["12"]["available"])
        self.assertIsNone(report["capacity"]["6"]["fits120"]["net_cents"])

    def test_reject_wrong_delta_late_reference_and_price_leakage(self):
        args = setup()
        for table, field, value in (
            (0, "nq_buy", 301),
            (0, "nq_estimated", 1),
            (0, "nq_volume", 598),
            (0, "nq_minutes", 59),
            (0, "nq_close", 82246),
            (0, "prev_s", 80100),
            (0, "open_s", 76501),
            (0, "prev_mark", MARK - 1),
            (0, "grid_s_17", 26701),
            (0, "grid_tick_01", MARK + 7),
            (0, "r", 36),
            (1, "static_due_s", S + 1800),
            (2, "full_side", -1),
            (3, "qty", 3),
        ):
            changed = list(args)
            changed[table] = changed[table].assign(**{field: value})
            with self.subTest(table=table, field=field), self.assertRaises(ValueError):
                check(*changed)
