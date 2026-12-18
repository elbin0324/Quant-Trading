"""Portable Model 6 scoring works without the research dependencies."""

import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from quant import m6_predict as replay

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "scipy", "sklearn", "threadpoolctl"))


def fixture():
    cutoff = "2022-07-01"
    trained = "2022-06-30"
    contact = dict(date="2022-07-05", s=57001, features={"x_price": 1.00000001})
    group = dict(
        indices=list(range(6)),
        mean=[0],
        scale=[1],
        center=[0],
        base=[-1] * 6,
        coef=[[2], [0], [0], [0], [0], [0]],
        trees=[[[0, 1.0, 1, 2], [-1, 0, 2, 0, 0, 0, 0], [-1, 0, -2, 0, 0, 0, 0]]],
    )
    cal = {
        k: dict(beta=[1, 0] if k == "touch" else [0, 1], trained_through=trained)
        for k in replay.PLANS
    }
    model = dict(
        schema=replay.SCHEMA,
        asof=cutoff,
        trained_through=trained,
        sessions=[contact["date"]],
        features=["x_price"],
        plans=list(replay.PLANS),
        calibration=dict(asof=cutoff, trained_through=trained, plans=cal),
        groups=[group],
    )
    return model, contact


class PortableTests(unittest.TestCase):
    def test_float32_tree_branch_double_ridge_and_reference(self):
        model, contact = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "2022-07-01.json"
            path.write_text(json.dumps(model))
            actual = replay.predict(contact, directory)
            self.assertEqual(actual["asof"], "2022-07-01")
            self.assertAlmostEqual(actual["scores"]["touch"], 1.00000002, places=12)
            self.assertEqual(actual["scores"]["delay"], 2)
            self.assertEqual(actual["decision"], "delay")
            contact["expected_scores"] = actual["scores"].copy()
            self.assertTrue(replay.predict(contact, directory)["reference_checked"])
            contact["expected_scores"]["delay"] = -100
            with self.assertRaises(ValueError):
                replay.predict(contact, directory)

    def test_unsupported_date_feature_mismatch_and_corrupt_parameters(self):
        model, contact = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "2022-07-01.json"
            path.write_text(json.dumps(model))
            for change in (
                dict(date="2020-07-01"),
                dict(date="2026-12-12"),
                dict(date="2022-07-06"),
                dict(s=82800),
                dict(features={}),
                dict(features=dict(x_price=0, gross=10)),
                dict(features=dict(x_price=float("inf"))),
                dict(features=dict(x_price=True)),
            ):
                with self.assertRaises(ValueError):
                    replay.predict(contact | change, directory)
            for key, bad in (
                ("asof", "2022-01-01"),
                ("trained_through", "2022-07-01"),
                ("calibration", None),
            ):
                with self.assertRaises(ValueError):
                    replay.validate(model | {key: bad}, model["asof"])
            model["groups"][0]["trees"][0][0][2] = 0
            with self.assertRaises(ValueError):
                replay.validate(model, model["asof"])

    def test_route_and_schedule(self):
        self.assertEqual(replay.cutoff("2021-06-30"), "2021-01-01")
        self.assertEqual(replay.cutoff("2021-07-01"), "2021-07-01")
        self.assertEqual(replay.cutoff("2026-12-11"), "2026-07-01")
        self.assertEqual(replay.decision([0] * 6), ("touch", "cash"))
        self.assertEqual(replay.decision([-1, 2, 2, 0, 0, 0]), ("delay", "delay"))

    @unittest.skipUnless(RESEARCH, "requires research extra")
    def test_export_roundtrip_separate_masks_and_full_contact_check(self):
        import numpy as np
        import pandas as pd

        from quant import m6_learn as ml
        from tools import m6_export as export

        rng = np.random.default_rng(662)
        x = pd.DataFrame(rng.normal(size=(600, 4)), columns=["x_a", "x_b", "x_c", "x_d"])
        x = x.assign(s=np.arange(len(x)), date="2022-03-04")
        y = pd.DataFrame(rng.normal(size=(len(x), 6)), columns=ml.PLANS)
        y.loc[1, "reject"] = np.nan
        model = ml.fit(x, y, "2022-07-01")
        cal = fixture()[0]["calibration"]
        test = x.iloc[:21].assign(date="2022-07-05")
        saved = ml.raw(model, test)
        saved = pd.concat(
            [test[export.KEY], saved, ml.predict(cal, saved).add_prefix("ev_")], axis=1
        )
        saved["asof"] = model["asof"]
        obj = json.loads(json.dumps(export.convert(model, cal, test.date), allow_nan=False))
        self.assertEqual(len(obj["groups"]), 2)
        np.testing.assert_allclose(export.verify(obj, test, saved), 0, atol=1e-12)
        with self.assertRaises(ValueError):
            export.verify(obj, test, saved.assign(ev_retest=500))
