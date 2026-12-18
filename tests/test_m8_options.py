"""Synthetic expiry, clock, frozen-strike and conditional-coverage checks."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m8_options as m
    from quant.m3_context import project
    from quant.sp_gamma import Surface
    from tools.m6_walls import valuations
    from tools.m8_options import coverage, verify_day

DAY, RECENT, OLDER = "2024-01-03", "2024-01-02", "2023-12-29"


def surface():
    return Surface(
        RECENT,
        DAY,
        np.array([0, 1, 7, 8, 30]),
        np.array([500, 501, 500, 499, 500]),
        np.full(5, 0.2),
        np.array([[2, 1], [5, 8], [8, 3], [2, 9], [7, 2]]),
        np.zeros((5, 2)),
        1,
        1,
    )


def book():
    slots = np.array([1, 2, 4, 77])
    values = np.full((4, 3, 1, 2), 2.0)
    values[:, 0, 0] = [[1, 1], [4, 2], [0, 0], [1, 3]]
    return dict(
        day=DAY,
        recent=RECENT,
        older=OLDER,
        slots=slots,
        stamps=m.CLOCKS[slots] - 2,
        basis=np.array([10.0, 0.0, 0.0, 0.0]),
        strikes=np.array([500]),
        values=values,
    )


def offers(*clocks):
    return pd.DataFrame(
        dict(date=DAY, trigger=clocks, plan="break", price=5000, trigger_mark=5000, d=1, atr=1)
    )


def fields(a, b):
    return pd.DataFrame(m.day_features(DAY, a, b), columns=m.COLUMNS, index=a.index)


@unittest.skipUnless(RESEARCH, "requires the research extra")
class OptionTests(unittest.TestCase):
    def test_calendar_expiry_boundaries_and_fixed_book(self):
        s = surface()
        slots, spots = np.array([1, 77]), np.array([500.0, 500.0])
        levels, data = m.concentrations(s, slots, spots)
        old = s.reprice(5 * slots, spots)
        np.testing.assert_equal(levels, old["levels"])
        np.testing.assert_allclose(data.sum(axis=1)[..., 0], old["calls"])
        np.testing.assert_allclose(data.sum(axis=1)[..., 1], old["puts"])
        np.testing.assert_allclose(data[:, 0].sum(axis=(1, 2)), old["zero"])
        self.assertGreater(data[1, 0, 1, 0], data[0, 0, 1, 0])
        np.testing.assert_equal(data[0, :, :, 0] > 0, [[0, 1, 0], [0, 1, 1], [1, 1, 0]])
        s.asof = DAY
        with self.assertRaises(ValueError):
            m.concentrations(s, slots, spots)

    def test_release_lag_no_carry_across_holes_and_close(self):
        a = offers(1000, 56101, 56102, 56401, 56402, 56701, 56702, 57002, 79199, 79200)
        x = fields(a, book())
        self.assertEqual(x.o_known.tolist(), [0, 0, 1, 1, 1, 1, 0, 1, 1, 0])
        self.assertEqual(x.o_prev.tolist(), [0, 0, 0, 0, 1, 1, 0, 0, 0, 0])
        self.assertFalse(x.loc[x.o_known == 0].to_numpy().any())
        self.assertFalse(m.changes(x).loc[x.o_prev == 0].to_numpy().any())
        self.assertEqual(x.o_zero.iloc[7], 0)
        self.assertEqual(x.o_week.iloc[7], 1)
        self.assertEqual(x.o_term.iloc[7], 1)
        pd.testing.assert_series_equal(x.iloc[2], x.iloc[3], check_names=False)

    def test_fixed_basis_and_hand_calculation(self):
        # The old basis is ten points away. Both values must use the current strike projection.
        b = book()
        x = fields(offers(56402), b).iloc[0]
        self.assertAlmostEqual(x.o_zero_share, 6 / 14)
        self.assertAlmostEqual(x.o_zero_test, 6 / 14)
        self.assertAlmostEqual(x.o_zero_mix, 2 / 14)
        self.assertAlmostEqual(x.o_zero_local, 2 / 14)
        self.assertAlmostEqual(x.o_zero_response, 2 / 14)
        self.assertAlmostEqual(x.o_zero_turn, 2 / 14)
        self.assertAlmostEqual(x.o_zero_revalue, 4 / 12)
        self.assertAlmostEqual(x.o_zero_revision, 2 / 12)
        self.assertAlmostEqual(x.o_zero_pull, 0)
        b["basis"][0] = -5
        pd.testing.assert_series_equal(fields(offers(56402), b).iloc[0], x)

    def test_basis_direction_and_rights_are_separate(self):
        b = book()
        q = offers(56402, 56402, 56402, 56402)
        q["plan"] = ["break", "retest", "sweep", "reject"]
        q["trigger_mark"] = [4999, 5001, 5000, 5000]
        x = fields(q, b)
        self.assertGreater(x.o_zero_pull[0], 0)
        self.assertLess(x.o_zero_pull[1], 0)
        self.assertEqual(np.sign(x.o_zero_test).tolist(), [1, 1, -1, -1])
        b["values"] = b["values"][..., ::-1]
        swapped = fields(q, b)
        pd.testing.assert_frame_equal(m.unsigned(x), m.unsigned(swapped))
        np.testing.assert_allclose(m.signed(x), -m.signed(swapped))
        for name in ("revision", "turn", "revalue"):
            sign = 1 if name == "revalue" else -1
            np.testing.assert_allclose(x.filter(like=name), sign * swapped.filter(like=name))

    def test_prefix_invariance_future_tape_and_no_fill_fields(self):
        b = book()
        a = offers(56102, 56401)
        expected = fields(a, b)
        b["values"][1:] = np.nan
        b["stamps"][1:] = 0
        b["basis"][1:] = np.nan
        pd.testing.assert_frame_equal(expected, fields(a.assign(gross=-1, exit=12), b))
        with self.assertRaises(ValueError):
            fields(offers(56402), b)

    def test_invalid_clocks_and_chains_rejected(self):
        a = offers(56402)
        for field, bad in (
            ("recent", DAY),
            ("older", RECENT),
            ("day", RECENT),
            ("slots", np.array([1, 2, 2, 77])),
            ("stamps", np.array([56098, 56400, 56999, 78899])),
            ("stamps", np.array([56093, 56398, 56999, 78899])),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                fields(a, {**book(), field: bad})
        for field, bad in (("plan", "other"), ("d", 0), ("atr", 0), ("trigger", 56401.5)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                fields(a.assign(**{field: bad}), book())
        b = book()
        b["values"][0, 0, 0, 1] = -1
        with self.assertRaises(ValueError):
            fields(a, b)

    def test_missing_dates_order_and_disjoint_predictors(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "manifest.json").write_text(json.dumps(dict(days=[DAY])))
            np.savez(folder / f"{DAY}.npz", **book())
            a = offers(56402, 56402, 56102)
            a.iloc[1, 0] = "2024-01-04"
            a.index = [10, 3, 10]
            x = m.features(a, folder)
            self.assertTrue(x.index.equals(a.index))
            self.assertEqual(x.o_known.tolist(), [1, 0, 1])
            self.assertEqual(x.o_prev.tolist(), [1, 0, 0])
            blocks = pd.concat([m.unsigned(x), m.signed(x), m.changes(x)], axis=1)
            self.assertTrue(blocks.columns.is_unique)
            self.assertTrue(x.dtypes.eq(np.dtype("float64")).all())
            pieces = [m.features(a.iloc[[j]], folder) for j in range(len(a))]
            pd.testing.assert_frame_equal(x, pd.concat(pieces))

    def test_rebuild_is_strictly_before_boundary_and_matches_legacy(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in ("m2", "m3aux", "m3walls", "m6walls"):
                (folder / name).mkdir()
            t = np.arange(56040, 56401, 3)
            spot = 500 + 0.1 * (t % 2)
            tape = np.column_stack((t, 10 * spot + 1.25))
            s = surface()
            maps = project(s, tape, spot)
            prior = valuations(s, OLDER, tape, spot, maps)
            np.save(folder / "m2" / f"{DAY}.npy", tape)
            np.save(folder / "m3walls" / f"{DAY}.npy", maps)
            np.savez(folder / "m6walls" / f"{DAY}.npz", **prior)
            spot[-1] = 900.0
            np.save(folder / "m3aux" / f"{DAY}.npy", np.column_stack((t, spot)))
            b = verify_day(DAY, s, SimpleNamespace(asof=OLDER), folder)
            np.testing.assert_equal(b["stamps"], [56097, 56397])
            np.testing.assert_equal(b["spots"], spot[[-102, -2]])
            (folder / "manifest.json").write_text(json.dumps(dict(days=[DAY])))
            np.savez(folder / f"{DAY}.npz", **b)
            a = offers(56101, 56102, 56401, 56402, 56702, 79200)
            stats = coverage(a, folder, folder)
            self.assertEqual((stats["mapped"], stats["adjacent"], stats["zero"]), (3, 1, 3))
            maps[2, 4] = 0
            np.save(folder / "m3walls" / f"{DAY}.npy", maps)
            with self.assertRaises(ValueError):
                coverage(a, folder, folder)
            with self.assertRaises(ValueError):
                verify_day(DAY, s, SimpleNamespace(asof=OLDER), folder)
