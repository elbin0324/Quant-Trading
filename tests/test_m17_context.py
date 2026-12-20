"""ETF archive alignment, freshness, embargo and audit checks for V17."""

import unittest
from collections import Counter
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m17_context as ctx
    from tools import m17_context as report

DAY = "2025-01-07"
S = 59400
T0, T1 = S - 960, S - 60


def samples():
    t = np.arange(T0 - 240, T1 + 121)
    x = np.tile((100.0 + 0.01 * (t % 2))[:, None], (1, 7))
    # ETF order SPY XLK XLF XLP XLY HYG TLT.
    x[t == T1] += [0.1, 0.2, 0.1, -0.1, 0.3, -0.1, 0.1]
    return np.column_stack((t, x))


def week():
    # Descending IDs, one invalid ES and a duplicate second with different ETF prices.
    text = """ID,TimeStamp,/ES,/NQ,TLT,SPY,XLK,XLF,XLP,XLY,HYG
6,2025-01-07 16:00:00,5000,20000,101,501,20,30,40,50,60
5,01/07/2025 10:29:00,5001,20001,103,999,20,30,40,50,60
4,2025-01-07 10:29:00,5000,20000,102,501,20,30,40,50,60
3,2025-01-07 10:29:00,5000.1,20000,104,998,20,30,40,50,60
2,2025-01-07 10:28:58.123,5000,20000,105,997,20,30,40,50,60
1,2025-01-07 10:28:57.000,5000,20000,101,500,20,30,40,50,60
"""
    return text.encode("utf-8-sig")


@unittest.skipUnless(RESEARCH, "research extra")
class ContextTests(unittest.TestCase):
    def test_spreads_and_prefix(self):
        raw = samples()
        panel = ctx.measure(DAY, raw)
        row = panel.iloc[0]
        self.assertEqual((row.c_ok, row.c_start, row.c_end), (1, T0, T1))
        self.assertAlmostEqual(row.c_sector, 0.125)
        self.assertAlmostEqual(row.c_sign, 0.5)
        self.assertAlmostEqual(row.c_cyclic, 2)
        self.assertAlmostEqual(row.c_bond, -1)
        self.assertEqual(panel.c_ok.sum(), 1)
        report.prefix(DAY, raw, panel)
        raw[raw[:, 0] > T1, 1:] = np.nan
        pd.testing.assert_frame_equal(panel, ctx.measure(DAY, raw), check_exact=True)
        report.validate(panel, [DAY])

    def test_stale_missing_and_data_breaks(self):
        raw = samples()
        for case in ("flat", "missing", "jump", "gap", "freeze"):
            with self.subTest(case=case):
                a = raw.copy()
                t = a[:, 0]
                if case == "flat":
                    a[(t >= T1 - 60) & (t <= T1), 6] = 100.0
                elif case == "missing":
                    a[t == T0 + 60, 2] = np.nan
                elif case == "jump":
                    a[t == T0 + 90, 3] += 1
                elif case == "gap":
                    a = a[(t < T0 + 100) | (t > T0 + 110)]
                else:
                    a[(t >= T0 + 100) & (t <= T0 + 310), 4] = 100
                panel = ctx.measure(DAY, a)
                self.assertEqual(panel.c_ok.sum(), 0)
                self.assertFalse(panel[list(ctx.FEATURES)].any().any())
                if case == "flat":
                    self.assertEqual(panel.age_end.iat[0], 60)

    def test_lag_clock_and_ratio_limit(self):
        x = samples()
        at_six = ctx.measure(DAY, x[x[:, 0] <= T1 - 6]).iloc[0]
        self.assertEqual((at_six.c_ok, at_six.c_end, at_six.age_end), (1, T1 - 6, 6))
        at_seven = ctx.measure(DAY, x[x[:, 0] <= T1 - 7]).iloc[0]
        self.assertEqual((at_seven.c_ok, at_seven.c_end, at_seven.age_end), (0, -1, -1))
        x[x[:, 0] >= T1 - 200, 5] += (x[x[:, 0] >= T1 - 200, 0] - (T1 - 200)) / 100
        self.assertEqual(ctx.measure(DAY, x).c_cyclic.iat[0], 4)
        x[3, 0] = x[2, 0]
        with self.assertRaises(ValueError):
            ctx.measure(DAY, x)
        with self.assertRaises(ValueError):
            ctx.measure(DAY, x[:, :7])

    def test_archive_sort_header_and_fresh_day(self):
        counts = Counter()
        source = ctx.weekly(BytesIO(week()))
        [(day, rows)] = ctx.by_day([source], counts)
        self.assertEqual((day, counts["duplicate"]), (DAY, 1))
        raw = np.array([[T1 - 3, 5000, 20000, 0, 0], [T1, 5000, 20000, 0, 0]])
        seen = ctx.align(day, raw, rows)
        np.testing.assert_array_equal(seen[:, 1], [500, 501])
        np.testing.assert_array_equal(seen[:, -1], [101, 102])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "week.csv"
            path.write_bytes(week().replace(b",", b"\t"))
            pd.testing.assert_frame_equal(ctx.fresh_day(day, raw, path), ctx.measure(day, seen))
            with self.assertRaises(ValueError):
                ctx.fresh_day(day, raw[:1], path)
            path.write_bytes(week().split(b"\n", 1)[1])
            pd.testing.assert_frame_equal(ctx.fresh_day(day, raw, path), ctx.measure(day, None))
        with self.assertRaises(ValueError):
            ctx.weekly(BytesIO(week().replace(b"XLY", b"XLF")))

    def test_coverage_audit(self):
        panel = ctx.measure(DAY, samples())
        report.validate(panel, [DAY])
        for field, value in (("c_sign", 0.8), ("c_end", T1 + 1), ("age_end", 60), ("c_ok", 0)):
            bad = panel.copy()
            bad.at[0, field] = value
            with self.assertRaises(ValueError):
                report.validate(bad, [DAY])
        late = samples()
        panel = ctx.measure(DAY, late[late[:, 0] > T1])
        self.assertEqual(panel.c_start.iat[0], -1)
        self.assertEqual(panel.c_end.iat[0], -1)
        report.validate(panel, [DAY])

    def test_folded_and_signed_contributions_and_fallback(self):
        fitted = {
            "2025": {
                "es": dict(
                    terms=["es_return"],
                    common_center=[0.0],
                    common_coef=[0.02, 0.0],
                    direction_coef=[0.10],
                ),
                "breadth": dict(
                    terms=["es_return", *ctx.FEATURES],
                    common_center=[0.0, 0.5, 0.0, 0.0, 0.0],
                    common_coef=[0.01, 0.02, 0.03, 0.0, 0.0, 0.0],
                    direction_coef=[0.04, 0.05, 0.0, 0.0, 0.0],
                ),
            }
        }
        accepted = pd.DataFrame(
            dict(
                date=DAY,
                s=[S, S + 1800],
                pts=10,
                c_ok=[1, 0],
                es_return=[0.5, -1.0],
                c_sector=[1.5, 0.0],
                c_sign=0,
                c_cyclic=0,
                c_bond=0,
                breadth_common=[2.5, 1.0],
                breadth_direction=[4.75, -5.0],
                breadth_side=[1, -1],
            )
        )
        traced = report.contributions(accepted, fitted).set_index("s")
        self.assertAlmostEqual(traced.at[S, "es_common"], 1.0)
        self.assertAlmostEqual(traced.at[S, "c_sector_common"], 1.5)
        self.assertAlmostEqual(traced.at[S, "c_sector_signed"], 3.75)
        self.assertEqual(traced.at[S + 1800, "es_signed"], 5.0)
        self.assertEqual(traced.at[S + 1800, "c_sector_common"], 0.0)
        with self.assertRaises(ValueError):
            report.contributions(accepted.assign(breadth_direction=0.0), fitted)
