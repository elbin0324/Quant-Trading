"""Chronology, accounting and independent numerical checks for Model 2."""

import json
import math
import unittest
from collections import Counter
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from quant import m2_fit as m

RESEARCH = all(find_spec(name) for name in ("numpy", "threadpoolctl"))
if RESEARCH:
    import numpy as np


def panel():
    """Unequal event counts, idle dates, an extreme outlier and canceled attempts."""
    rows, days = [], []
    for year in range(2020, 2024):
        for d in range(1, 9):
            day = f"{year}-01-{d:02d}"
            days.append(day)
            for i in range(2 * d if d < 8 else 0):
                kind = (i + d) % 3
                x = math.sin(1.5 * (year + i) + d)
                inputs = {k: float(j == kind) for j, k in enumerate(m.KINDS)}
                inputs.update(signal=x, age=d, constant=1)
                risk = 10 + 2 * i
                r = 0.8 * abs(x) + (kind - 1) * x + 0.1 * math.cos(i)
                cost = 0 if i == 3 else 3.72
                gross = r * risk if cost else 0
                rows.append(dict(date=day, features=inputs, risk=risk, gross=gross, cost=cost))
    rows[6]["gross"] = 100_000
    return rows, days


def reference(train, test, blend):
    """Independent augmented least-squares implementation with explicit interactions."""
    names = sorted(train[0]["features"])

    def matrix(rows):
        return np.array([[r["features"][k] for k in names] for r in rows])

    counts = Counter(r["date"] for r in train)
    w = np.array([1 / math.sqrt(counts[r["date"]]) for r in train])
    w /= w.sum()

    def fit(x, y, alpha):
        design = np.c_[np.ones(len(x)), x]
        shrink = math.sqrt(alpha) * np.eye(design.shape[1])[1:]
        a = np.vstack((design * np.sqrt(w[:, None]), shrink))
        b = np.r_[y * np.sqrt(w), np.zeros(len(shrink))]
        return np.linalg.lstsq(a, b, rcond=None)[0]

    x, u = matrix(train), matrix(test)
    y = np.clip([r["gross"] / r["risk"] for r in train], -4, 4)
    center = np.average(x, weights=w, axis=0)
    sd = np.sqrt(np.average((x - center) ** 2, weights=w, axis=0))
    sd[sd < 1e-9] = 1
    z, v = [np.clip((a - center) / sd, -4, 4) for a in (x, u)]
    beta = fit(z, y, 0.1)
    prediction = beta[0] + v @ beta[1:]
    if blend:

        def expanded(raw, norm):
            terms = [np.abs(norm)]
            for k in m.KINDS:
                j = names.index(k)
                terms.append(norm * (raw[:, j] - center[j])[:, None])
            return np.column_stack(terms)

        theta = fit(expanded(x, z), y - beta[0] - z @ beta[1:], 0.25)
        prediction += 0.5 * (theta[0] + expanded(u, v) @ theta[1:])
    return prediction


@unittest.skipUnless(RESEARCH, "requires research extra")
class EventForecast(unittest.TestCase):
    def setUp(self):
        self.rows, self.days = panel()

    def test_annual_fit_and_calibration_reproduced_independently(self):
        train = [r for r in self.rows if r["date"] < "2023"]
        future = [r for r in self.rows if r["date"] >= "2023"]
        future[0]["features"]["age"] = 999
        future[1]["features"]["signal"] = -1e6
        count = Counter(r["date"] for r in train)
        w = np.array([1 / math.sqrt(count[r["date"]]) for r in train])
        cost = np.average([r["cost"] for r in train], weights=w)
        for variant in ("linear", "blend"):
            model = m.fit(self.rows, self.days, 2023, variant=variant)
            pred = [m.score(model, r["features"], r["risk"]) for r in future]
            expected = reference(train, future, variant == "blend")
            np.testing.assert_allclose([p["raw_r"] for p in pred], expected, atol=1e-11)
            self.assertAlmostEqual(model["cost"], cost)
            self.assertLess(cost, 3.72)
            self.assertEqual(model["n_train"], len(train))
            self.assertEqual(model["asof"], "2022-01-07")
            self.assertEqual(model["calibration_days"], 16)
            expected_folds = []
            out = []
            for year in ("2021", "2022"):
                early = [r for r in train if r["date"] < year]
                test = [r for r in train if r["date"][:4] == year]
                out.extend(reference(early, test, variant == "blend"))
                expected_folds.append(dict(year=int(year), train=len(early), scored=len(test)))
            self.assertEqual(model["folds"], expected_folds)
            self.assertEqual(model["n_calibration"], len(out))
            u = w[-len(out) :]
            u = u / u.mean()
            y = np.array([r["gross"] / r["risk"] for r in train[-len(out) :]])
            f = np.average(out, weights=u)
            g = np.average(y, weights=u)
            slope = (12.5 + sum(u * (out - f) * (y - g))) / (25 + sum(u * (out - f) ** 2))
            slope = min(1, max(0, slope))
            self.assertAlmostEqual(model["cal_slope"], slope)
            self.assertAlmostEqual(model["cal_intercept"], g - slope * f)
            risk = np.array([r["risk"] for r in train[-len(out) :]])
            prior_rank = g + slope * (out - f) - cost / risk
            self.assertAlmostEqual(model["threshold"], sorted(prior_rank)[-40])
            self.assertEqual(model["calibration_ranked"], 40)
            for p, r in zip(pred, future):
                self.assertAlmostEqual(p["rank"], p["net"] / r["risk"])
                self.assertAlmostEqual(p["net"], p["gross"] - cost)
                self.assertEqual(p["ranked"], p["rank"] >= model["threshold"])
                self.assertEqual(p["eligible"], p["ranked"] and p["net"] > 0)

    def test_future_and_corrupted_cache_copy_cannot_affect_scores(self):
        expected = m.fit(self.rows, self.days, 2022)
        other = m.fit(self.rows, self.days, 2022)
        other["params"]["mean"][0] = 1e9
        early = [r for r in self.rows if r["date"] < "2022"]
        # Future rows deliberately have no usable inputs.
        remaining = [r for r in self.days if r < "2022"]
        self.assertEqual(m.fit([{"date": "2022-01-01"}] + early, remaining, 2022), expected)
        early[0]["gross"] -= 3
        self.assertNotEqual(m.fit(early, remaining, 2022), expected)

    def test_portable_model_and_attribution(self):
        for variant in ("blend", "linear"):
            model = m.fit(self.rows, self.days, 2022, variant=variant)
            with TemporaryDirectory() as directory:
                file = Path(directory) / "fit.json"
                m.save(model, file)
                with self.assertRaises(FileExistsError):
                    m.save(model, file)
                saved = m.load(file)
                self.assertEqual(model, saved)
                malformed = deepcopy(model)
                malformed["params"]["scale"][0] = 0
                file.write_text(json.dumps(malformed))
                with self.assertRaises(ValueError):
                    m.load(file)
            for row in self.rows[-30:]:
                x = dict(reversed(list(row["features"].items())))
                risk = row["risk"]
                pred = m.score(saved, x, risk)
                self.assertEqual(pred, m.score(model, row["features"], risk))
                breakdown = m.explain(saved, x, risk)
                self.assertEqual(breakdown["contributions"].keys(), x.keys())
                gross = breakdown["baseline"] + sum(breakdown["contributions"].values())
                self.assertAlmostEqual(gross, pred["gross"])
                self.assertAlmostEqual(gross - breakdown["cost"], pred["net"])

    def test_score_cutoff_does_not_force_any_trades(self):
        for r in self.rows:
            r.update(features={"constant": 1}, risk=12, gross=0, cost=3.72)
        model = m.fit(self.rows, self.days, 2022)
        result = m.score(model, dict(constant=1), 20)
        self.assertTrue(result["ranked"])
        self.assertFalse(result["eligible"])
        self.assertAlmostEqual(result["net"], -3.72)
        self.assertEqual(model["calibration_ranked"], model["n_calibration"])
        for r in self.rows:
            r["cost"] = 0
        model = m.fit(self.rows, self.days, 2022)
        result = m.score(model, dict(constant=1), 20)
        self.assertTrue(result["ranked"])
        self.assertEqual(result["net"], 0)
        self.assertFalse(result["eligible"])

    def test_refuses_invalid_training_support_and_bad_events(self):
        for rows, days in (
            (self.rows, self.days[1:]),
            (self.rows, self.days + self.days[:1]),
            ([r for r in self.rows if r["date"][:4] != "2020"], self.days),
            ([r for r in self.rows if r["date"][:4] != "2021"], self.days),
            (self.rows + [{"date": self.days[0]}], self.days),
        ):
            with self.assertRaises(ValueError):
                m.fit(rows, days, 2022)
        for change in (dict(risk=0), dict(gross=math.inf), dict(cost=-1), dict(cost=0, gross=5)):
            rows = [dict(self.rows[0], **change)] + self.rows[1:]
            with self.assertRaises(ValueError):
                m.fit(rows, self.days, 2022)
        for variant in ("linear", "blend"):
            model = m.fit(self.rows, self.days, 2022, variant=variant)
            x = self.rows[0]["features"]
            bad = dict(x)
            bad["other"] = bad.pop("signal")
            for features, risk in (
                (x, 0),
                (x, math.inf),
                (bad, 30),
                (dict(x, signal=math.nan), 30),
                (dict(x, failure=1, retest=1), 30),
                (dict(x, extra=1), 30),
            ):
                with self.assertRaises(ValueError):
                    m.score(model, features, risk)
