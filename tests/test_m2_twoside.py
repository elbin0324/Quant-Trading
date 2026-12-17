"""Checks for independently marked follow/fade training and the activity control."""

import json
import math
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from quant import m2_twoside as dual

RESEARCH = all(find_spec(name) for name in ("numpy", "threadpoolctl"))
if RESEARCH:
    import numpy as np


def panel():
    days, rows = [], []
    for year in (2020, 2021, 2022):
        for day in range(1, 21):
            d = f"{year}-01-{day:02d}"
            days.append(d)
            for i in range(36):
                cash = i % 2
                risk = (15, 30, 40)[i // 2 % 3]
                x = math.sin(day * 0.3 + i * 2.1 + year)
                diff = (2 * cash - 1) * x
                common = 0.2 * cash - 0.25
                rows.append(
                    dict(
                        date=d,
                        features=dict(cash_hours=cash, pressure=x),
                        follow=dict(risk=risk, cost=3.72, gross=risk * (common + diff)),
                        fade=dict(risk=risk, cost=3.72, gross=risk * (common - diff)),
                    )
                )
    return rows, days


@unittest.skipUnless(RESEARCH, "requires research extra")
class TwoSides(unittest.TestCase):
    def setUp(self):
        self.rows, self.days = panel()

    def test_directional_interactions_and_shared_path_payoff(self):
        model = dual.fit(self.rows, self.days, 2022)
        train = [r for r in self.rows if r["date"] < "2022"]
        # Equal numbers of events per session allow an unweighted check.
        x = np.array([[r["features"][k] for k in model["features"]] for r in train])
        y = np.array([[r[k]["gross"] / r[k]["risk"] for k in ("follow", "fade")] for r in train])
        z = (x - x.mean(axis=0)) / x.std(axis=0)
        m = x[:, 0].mean()
        a = np.column_stack((np.ones(len(x)), z, z * (x[:, :1] - m)))
        ridge = np.diag([0, 1, 1, 1, 1]) * len(a) * 0.1
        beta = np.linalg.solve(a.T @ a + ridge, a.T @ ((y[:, 0] - y[:, 1]) / 2))
        rms = np.sqrt(np.mean((a @ beta) ** 2))
        self.assertAlmostEqual(model["params"]["direction_scale"], rms)
        for cash in (0, 1):
            for value in (-2, 2):
                inp = dict(cash_hours=cash, pressure=value)
                p = dual.score(model, inp, 30)
                v = ([cash, value] - x.mean(axis=0)) / x.std(axis=0)
                d = np.r_[1, v, (cash - m) * v] @ beta
                expected = ((cash * 0.2 - 0.25) * 720 - 0.15 * 100) / 820
                self.assertAlmostEqual(p["common_r"], expected)
                self.assertAlmostEqual(p["direction_r"], d)
                self.assertAlmostEqual(p["raw_r"], expected + abs(d))
                self.assertAlmostEqual(p["activity_rank"], abs(d) / rms)
                self.assertEqual(p["fade"], (cash == 0) == (value > 0))
                self.assertAlmostEqual(p["net"], p["gross"] - 3.72)
                parts = dual.explain(model, inp, 30)
                total = parts["baseline"] + sum(parts["contributions"].values())
                self.assertAlmostEqual(total, p["gross"])

    def test_invert_calibration_labels_preserves_earlier_choices(self):
        model = dual.fit(self.rows, self.days, 2022)
        for r in self.rows:
            if r["date"].startswith("2021"):
                r["follow"], r["fade"] = r["fade"], r["follow"]
        inverted = dual.fit(self.rows, self.days, 2022)
        # Both sets of 2021 choices must use the unchanged 2020 estimator.
        # Calibrating on best realized sides would leave both intercepts unchanged.
        self.assertEqual(model["activity_cutoffs"], inverted["activity_cutoffs"])
        self.assertGreater(model["cal_intercept"], inverted["cal_intercept"])
        self.assertGreater(model["cal_slope"], inverted["cal_slope"])
        self.assertEqual(inverted["cal_slope"], 0)

    def test_grouped_activity_cutoffs_and_gate_independence(self):
        model = dual.fit(self.rows, self.days, 2022)
        self.assertEqual(model["calibration_ranked"], 50)
        for group, item in model["activity_cutoffs"].items():
            self.assertEqual(item["n"], 120)
            self.assertFalse(item["pooled"])
            self.assertEqual(item["ranked"], 8)
            cash = int(group.startswith("cash"))
            risk = (15, 30, 40)[int(group[-1])]
            x = dict(cash_hours=cash, pressure=100)
            prediction = dual.score(model, x, risk)
            self.assertEqual(prediction["activity_group"], group)
            self.assertTrue(prediction["activity"])
            no_edge = dual.score(dict(model, cost=500), x, risk)
            self.assertTrue(no_edge["activity"])
            self.assertFalse(no_edge["eligible"])
        # Purely flat comparisons do not create artificial directional strength.
        for r in self.rows:
            r["follow"] = r["fade"] = dict(risk=30, cost=0, gross=0)
        model = dual.fit(self.rows, self.days, 2022)
        self.assertTrue(model["activity_cutoffs"]["cash_0"]["pooled"])
        self.assertEqual(model["params"]["direction_scale"], 0.02)
        p = dual.score(model, self.rows[0]["features"], 30)
        self.assertFalse(p["fade"] or p["activity"] or p["eligible"])

    def test_training_support_calendar_and_portability(self):
        future = {"date": "2022-01-04"}
        unpriced = dict(date="2021-01-02", follow={}, fade=dict(reason="unresolved"))
        prior = [r for r in self.rows if r["date"] < "2022"]
        original = dual.fit(prior, self.days, 2022)
        model = dual.fit([future, unpriced] + self.rows, self.days, 2022)
        self.assertEqual(model, dict(original, n_omitted=1))
        self.assertEqual(model["n_train"], 1440)
        self.assertEqual(model["n_calibration"], 720)
        self.assertEqual(model["asof"], "2021-01-20")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "paired.json"
            dual.save(model, path)
            saved = dual.load(path)
            self.assertEqual(model, saved)
            bad = deepcopy(saved)
            bad["params"]["profiles"]["cash"]["beta"].clear()
            path.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                dual.load(path)
        for row in self.rows[-30:]:
            args = row["features"], row["follow"]["risk"]
            self.assertEqual(dual.score(model, *args), dual.score(saved, *args))
        for key, value in (("date", "2020-01-02"), ("risk", 0), ("cost", 7), ("gross", math.inf)):
            bad = deepcopy(self.rows[0])
            bad["fade"][key] = value
            with self.assertRaises(ValueError):
                dual.fit([bad] + self.rows, self.days, 2022)
        with self.assertRaises(ValueError):
            dual.score(model, dict(cash_hours=5, pressure=1), 10)
