"""V25 closing capacity, abstentions, calendar carry and independent settlement checks."""

import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from math import ceil, sqrt
from pathlib import Path

HAS_RESEARCH = all(find_spec(n) for n in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m25_funding import check
    from quant.m25_paths import convert

DAYS = ["2025-12-31", "2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]
S, MARK = 77380, 24000


def books(steps=(5, 10, 25, 28, 60), *, long=False, sign=1, end=1800, jump=False):
    rows, tapes, traces = [], {}, []
    for j, step in enumerate(steps):
        day = DAYS[j]
        e = dict(
            date=day,
            s=S,
            d=sign,
            r=max(12, ceil(1.5 * sqrt(6 * step * step))),
            mark=MARK,
            open_side=1,
            open_mark=MARK - 1,
            open_s=55800,
            prev_date=DAYS[j - 1] if j else "2025-12-30",
            prev_s=79199,
            prev_mark=MARK - sign,
        )
        for i in range(72):
            e[f"grid_s_{i:02d}"] = 55800 + 300 * i
            e[f"grid_tick_{i:02d}"] = MARK - 1 + (i % 2) * step
        rows.append(e)
        times = np.arange(0, end + 1, 3)
        offsets = np.where(times == 1800, 8, (times // 3) % 2)
        if jump and not j:
            offsets[(times >= 15) & (times <= 60)] = -2640
        tapes[day] = np.column_stack([S + times, (MARK + offsets) / 4])
        traces.append([day, S, times.tolist(), offsets.tolist()])
    events = pd.DataFrame(rows)
    original = pd.concat(
        [
            paths(day, raw, events[events.date == day].assign(d=1), horizon=1800)
            for day, raw in tapes.items()
        ],
        ignore_index=True,
    )
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "traces.json.gz"
        with gzip.open(file, "wt") as f:
            for trace in traces:
                f.write(json.dumps(trace) + "\n")
        timed = convert(events, original, file)
    scores = events[["date", "s"]].assign(
        full_side=sign,
        base_side=1,
        n_long_trail=1,
        n_short_trail=1,
        z_long_trail=1,
        z_short_trail=1,
    )
    live = scores.assign(full_side=1, base_side=0) if long else scores
    result = replay(DAYS, events, timed, live, tapes.__getitem__, deterministic=True)
    return events, timed, scores, *result


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Funding(unittest.TestCase):
    def test_closing_cap_and_carry_before_and_after_costs(self):
        report = check(*books())
        json.dumps(report, allow_nan=False)
        six, twelve = [report["capacity"][z] for z in ("6", "12")]
        self.assertEqual(six["fits120"]["n"], 3)
        self.assertEqual(six["extra240"]["n"], 1)
        self.assertEqual(twelve["extra240"]["n"], 2)
        self.assertEqual(twelve["over240"]["n"], 1)
        cap = six["caps"]["120"]
        self.assertEqual(cap["max_ticks_by_quantity"], {"1": 93, "2": 45, "3": 29})
        self.assertEqual(cap["scaled"]["qty"], {"1": 1, "2": 1, "3": 1})
        self.assertEqual(cap["one"]["net_cents"], 3 * (8 * 125 - 372))
        self.assertEqual(cap["scaled"]["net_cents"], 6 * (8 * 125 - 372))
        self.assertEqual(cap["funding_effect_cents"], 0)
        entry = report["funded"]["full_static"]["6"]
        annual = entry["annual"]
        self.assertEqual(annual["2025"]["end_cents"], 3000000 + 628)
        self.assertEqual(annual["2026"]["start_cents"], annual["2025"]["end_cents"])
        self.assertEqual(annual["2026"]["positions"], 2)
        self.assertEqual(annual["2026"]["days"], 4)
        self.assertEqual(annual["2026"]["return_pct"], 100 * 1256 / 3000628)
        self.assertEqual(annual["2026"]["marked_drawdown_cents"], 372)
        self.assertEqual(entry["worst_five_pct_n"], 1)

    def test_zero_sign_and_forced_long_keep_original_signals(self):
        self.assertEqual(check(*books((5,), sign=0))["approvals"], 0)
        args = books((5,), sign=0, long=True)
        self.assertEqual(check(*args, long=True)["approvals"], 1)
        with self.assertRaises(ValueError):
            check(*args)
        q = check(*books((5,), sign=-1))
        self.assertEqual(q["capacity"]["6"]["fits120"]["net_cents"], -1372)

    def test_unobserved_exit_withholds_cash(self):
        z = check(*books((5,), end=90))
        self.assertFalse(z["funded"]["full_static"]["6"]["available"])
        cap = z["capacity"]["6"]["caps"]["120"]
        self.assertIsNone(cap["funding_effect_cents"])
        self.assertIsNone(cap["scaled"]["net_cents"])
        self.assertEqual(cap["one"]["unpriced"], 1)

    def test_floor_reduces_quantity_even_without_rejecting_any_order(self):
        # The first day's gap leaves less than two units of headroom on day two.
        args = books((5, 10), jump=True)
        report = check(*args)
        timed = args[-1]["policies"]["full_fixed120"]["6"]
        self.assertEqual(timed["routing"], {"sent": 2})
        self.assertEqual(timed["qty"], {"1": 1, "2": 0, "3": 1})
        cap = report["capacity"]["6"]["caps"]["120"]
        self.assertEqual(cap["scaled"]["contracts"], 5)
        self.assertEqual(cap["funding_effect_cents"], -628)

    def test_reject_clock_price_quantity_or_wrong_previous_sign(self):
        original = books((5,))
        for i, key, value in (
            (0, "prev_s", 79200),
            (0, "grid_s_03", 56701),
            (0, "grid_tick_04", MARK + 150),
            (0, "prev_mark", MARK),
            (0, "s", 77390),
            (1, "static_reason", "target"),
            (1, "endpoint", MARK),
            (1, "static_net", 0),
            (2, "full_side", 0),
            (3, "qty", 2),
        ):
            changed = list(original)
            changed[i] = original[i].assign(**{key: value})
            with self.subTest(table=i, field=key), self.assertRaises(ValueError):
                check(*changed)
