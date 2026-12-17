"""Independent checks of the V1 decision panel and portable fits on synthetic inputs."""

import gzip
import json
import unittest
from dataclasses import replace
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

RESEARCH = all(
    find_spec(name)
    for name in ("numpy", "pandas", "exchange_calendars", "sklearn", "threadpoolctl")
)
if RESEARCH:
    import numpy as np
    from sklearn.ensemble import ExtraTreesRegressor

    from quant import v1_fit as fit
    from quant import v1_panel as panel
    from quant.sp_gamma import Surface, books
    from quant.sp_setup import full_sessions


OLDER, PRIOR, DAY = "2019-12-30", "2019-12-31", "2020-01-02"


def tape():
    return np.tile([100.0, 100.05, 99.95, 100.0, 1000.0], (390, 1))


def chains(*dates, expiry=DAY, positions=100):
    lines = ["date,expiry,right,strike,open_interest,iv"]
    for day in dates:
        for strike in range(95, 106):
            for side in "CP":
                lines.append(f"{day},{expiry},{side},{strike},{positions},0.2")
    return StringIO("\n".join(lines))


@unittest.skipUnless(RESEARCH, "requires the research extra")
class DecisionPanel(unittest.TestCase):
    def test_full_session_calendar_and_damaged_prefixes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            with gzip.open(path / "spy.csv.gz", "wt") as out:
                out.write("timestamp,open,high,low,close,volume\n")
                # Thanksgiving and the day after it must both be absent.
                for day in ("2013-11-27", "2013-11-28", "2013-11-29", "2013-12-02"):
                    for m in (30, 31, 32):
                        out.write(f"{day} 09:{m}:00,100,101,99,100,300\n")
                out.write("2013-11-27 09:31:00,100,101,99,100,300\n")
                out.write("2013-12-02 09:33:00,100,99,99,100,300\n")
                out.write("2013-12-02 09:34:00,100,101,99,100,300\n")
            days, _ = panel.load(path, end="2013-12-03")
        self.assertEqual(list(days)[-3:], ["2013-11-27", "2013-12-02", "2013-12-03"])
        self.assertEqual([len(days[d]) for d in list(days)[-3:]], [1, 3, 0])

    def test_2013_is_warmup_only_and_2014_requires_twenty_complete_sessions(self):
        dates = full_sessions("2013-11-01", "2014-01-03")
        for start, first in ((0, "2014-01-02"), (-21, "2014-01-03")):
            days = {d: tape() for d in dates[start:]}
            result = panel.build(days, [chains(*dates[-4:-1], expiry="2014-01-03")])
            self.assertEqual(result.dates[0], first)
            self.assertTrue(result.has_book.all())

    def test_unrounded_true_range_and_whole_cent_brackets(self):
        history = [tape() for _ in range(20)]
        for i, prior in enumerate(history):
            prior[25:35, 1] = 100.03 if i < 10 else 100.07
            prior[35, 1] = 150
        history[-1][25:35, 1] = 110
        bars = tape()
        bars[34] = [100.19, 100.21, 100.18, 100.20, 500]
        # The final bar includes a gap from the last close. One outlying
        # history must not move the same-clock median away from 10 cents.
        risk = panel.unit(bars, history, np.array([35]))
        self.assertAlmostEqual(risk[0], 0.7 * (9 * 0.10 + 0.21) / 10 + 0.3 * 0.10)
        bars[:, :4] = 100
        floor = panel.unit(bars, [bars] * 20, np.array([35]))
        self.assertEqual(floor[0], 0.04)
        stop, target = panel.widths(np.r_[risk, floor])
        np.testing.assert_array_equal(stop[:, :4], [[14, 14, 20, 20], [5, 5, 8, 8]])
        np.testing.assert_array_equal(target[:, :4], [[19, 19, 33, 33], [7, 7, 12, 12]])
        self.assertTrue(np.isposinf(stop[:, 4:]).all() and np.isposinf(target[:, 4:]).all())

    def test_rejection_uses_pre_window_wall_price_and_clock(self):
        (_, older), (_, recent) = books(chains(OLDER, PRIOR))
        # Put inventory tripled on every common strike, calls did not change.
        recent = replace(recent, oi=recent.oi * [1, 3])
        surface = Surface.prepare(DAY, 100, recent, older)
        bars = tape()
        bars[29] = [100.8, 100.8, 100.8, 100.8, 500]
        bars[30, 1] = 101.01
        bars[30:35, 4] *= 2
        args = DAY, bars, [tape()] * 20, np.array([35])
        _, gamma, info, risk = panel.design(*args, surface)
        # The ATM wall moved from 101 to 100. Spot closed exactly on the new wall.
        self.assertEqual(info["call"][0], 100)
        self.assertAlmostEqual(gamma["call_shift"][0], -1 / risk[0])
        self.assertEqual(gamma["call_reject"][0], 1)
        self.assertAlmostEqual(gamma["call_retest"][0], np.log(2))
        self.assertAlmostEqual(gamma["expiry_share"][0], 1)
        self.assertEqual(gamma["call_oi_delta"][0], 0)
        self.assertAlmostEqual(gamma["put_oi_delta"][0], 0.5)
        self.assertAlmostEqual(gamma["imbalance"][0], -0.5)
        now = surface.reprice([35], [100])
        past = surface.reprice([30], [100.8])
        self.assertAlmostEqual(
            gamma["repricing"][0], np.log(now["calls"].sum() / past["calls"].sum())
        )
        for wrong in (replace(surface, asof=DAY), replace(surface, day=PRIOR)):
            with self.assertRaises(ValueError):
                panel.design(*args, wrong)

    def test_future_bars_and_same_day_book_cannot_change_decision(self):
        days = {d: tape() for d in full_sessions("2019-11-01", DAY)[-21:]}
        days[DAY][35:, :4] += np.arange(355)[:, None] / 100
        full = panel.build(days, [chains(OLDER, PRIOR), chains(DAY)])
        np.testing.assert_array_equal(full.t, np.arange(35, 376, 2))
        self.assertTrue(full.has_book.all())
        self.assertEqual(full.audit[DAY]["chain"], PRIOR)
        np.testing.assert_array_equal(full.marks.entry_at[0], 36)
        np.testing.assert_array_equal(full.delayed.entry_at[0], 37)
        np.testing.assert_allclose(full.marks.entry_px[0], 100.01)
        np.testing.assert_allclose(full.outcomes[0], [0.3, -0.3, 0.8, -0.8, 0.5, -0.5])

        # Price and book changes both occur at or after this decision boundary.
        days[DAY][35:, :4] = 99
        days[DAY][35:, 4] *= 100
        changed = panel.build(days, [chains(OLDER, PRIOR), chains(DAY, positions=10_000)])
        self.assertFalse(np.allclose(full.outcomes[0], changed.outcomes[0]))
        days[DAY] = days[DAY][:35]
        prefix = panel.build(days, [chains(OLDER, PRIOR)])
        self.assertEqual(prefix.audit[DAY]["decisions"], 1)
        self.assertTrue(np.isnan(prefix.outcomes).all())
        for name in ("chart", "gamma", "info", "risk", "spot"):
            for other in (changed, prefix):
                np.testing.assert_allclose(getattr(full, name)[0], getattr(other, name)[0])

    def test_book_gaps_require_two_new_books_and_a_previous_close(self):
        dates = full_sessions("2019-11-01", "2020-01-08")
        days = {d: tape() for d in dates}
        days["2020-01-07"] = tape()[:389]
        # No chain for Jan 2. Jan 8 has both chains but no prior close.
        observations = [OLDER, PRIOR, "2020-01-03", "2020-01-06", "2020-01-07"]
        result = panel.build(days, [chains(*observations, expiry="2020-01-10")])
        for day in dates[-5:]:
            allowed = day in (DAY, "2020-01-07")
            mask = result.dates == day
            self.assertEqual(mask.sum(), 171)
            np.testing.assert_array_equal(result.has_book[mask], allowed)
            self.assertTrue(np.isfinite(result.chart[mask]).all())
            if not allowed:
                self.assertTrue(np.isnan(result.gamma[mask]).all())
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            list(panel.lagged(dates, [chains(OLDER, PRIOR), chains(PRIOR)]))

    def test_six_incomplete_days_reset_history_only_after_the_sixth(self):
        dates = full_sessions("2019-11-01", "2020-03-02")
        days = {d: tape() for d in dates}
        i = dates.index(DAY)
        for d in dates[i + 1 : i + 7]:
            days[d] = days[d][:35]
        audit = panel.build(days, [chains(OLDER, PRIOR)]).audit
        self.assertEqual(audit[dates[i + 6]]["decisions"], 1)
        for d in dates[i + 7 : i + 27]:
            self.assertEqual(audit[d]["decisions"], 0)
        self.assertEqual(audit[dates[i + 27]]["decisions"], 171)


def annual_panel():
    # The only complete training row with a book favors the opposite direction.
    dates = np.array(
        [
            "2014-01-02",
            "2015-01-02",
            "2016-01-04",
            "2016-12-30",
            "2017-01-03",
            "2017-02-01",
            "2017-03-01",
            "2018-01-02",
            "2018-03-01",
        ]
    )
    chart = np.array([1, 1, 1, 1000, 2, 8, 9, 4, 3], float)[:, None]
    gamma = np.array([np.nan, np.nan, 1, 2, 3, np.nan, 1, np.nan, 1])[:, None]
    move = np.array([4, 4, -3, 1, 2, 6, 3, 5, -5], float)
    outcomes = np.tile(np.column_stack([move, -move]), 3)
    outcomes[3, 4] = np.nan
    outcomes[6, 1] = np.nan
    return SimpleNamespace(
        dates=dates,
        chart=chart,
        gamma=gamma,
        has_book=np.isfinite(gamma[:, 0]),
        outcomes=outcomes,
        schema=[["price"], ["book"], ["wall"]],
    )


@unittest.skipUnless(RESEARCH, "requires the research extra")
class Forecasts(unittest.TestCase):
    def test_portable_ensemble_matches_independent_fit_on_unseen_rows(self):
        rng = np.random.default_rng(7713)
        x = rng.normal(size=(6000, 8))
        x[0, 0] = 100
        x[:, -1] = 9
        test = rng.normal(size=(300, 8))
        test[::3, 1] = -1e5
        y = 3 * x[:, :6] + np.sign(x[:, 3:4])
        model = json.loads(json.dumps(fit.fit_one(x, y), allow_nan=False))
        self.assertEqual(len(model["trees"]), 48)
        self.assertEqual(model["scale"][-1], 1)
        # Construct the paired responses separately, clipping before differencing.
        long, short = np.clip(y, -6, 6).reshape(len(y), 3, 2).transpose(2, 0, 1)
        target = np.c_[long - short, long + short] / 2
        scale = x.std(axis=0)
        scale[-1] = 1
        z = np.clip((x - x.mean(axis=0)) / scale, -5, 5)
        u = np.clip((test - x.mean(axis=0)) / scale, -5, 5)
        # Solve the ridge normal equations with an unpenalized intercept.
        centered = z - z.mean(axis=0)
        slopes = np.linalg.solve(
            centered.T @ centered / len(x) + 0.04 * np.eye(x.shape[1]),
            centered.T @ (target - target.mean(axis=0)) / len(x),
        )
        ridge = target.mean(axis=0) + (u - z.mean(axis=0)) @ slopes
        forest = ExtraTreesRegressor(
            n_estimators=48,
            max_depth=7,
            min_samples_leaf=256,
            max_features=0.25,
            bootstrap=True,
            max_samples=len(x),
            random_state=20417,
        ).fit(z, target)
        direction, common = np.split(0.6 * ridge + 0.4 * forest.predict(u), 2, axis=1)
        pooled = direction + (direction.mean(axis=1, keepdims=True) - direction) / 4
        expected = np.empty((len(test), 6))
        expected[:, ::2], expected[:, 1::2] = common + pooled, common - pooled
        np.testing.assert_allclose(fit.score_one(model, test), expected, atol=1e-11, rtol=1e-11)

    def test_selection_calibration_prior_clipping_and_missing_winner(self):
        cal = fit.Calibration()
        self.assertEqual(cal.slope, 0.5)
        raw = np.full((4, 6), -2.0)
        raw[np.arange(4), [2, 4, 0, 1]] = [1, 2, -1, 4]
        actual = np.full_like(raw, 20)
        actual[np.arange(4), [2, 4, 0, 1]] = [50, -3, -10, np.nan]
        cal.update(raw, actual)
        self.assertEqual(cal.count, 3)
        self.assertAlmostEqual(cal.slope, (12.5 + 6 - 6 + 6) / (25 + 1 + 4 + 1))
        for value, bound in [(10, 1), (-10, 0)]:
            cal = fit.Calibration()
            cal.update(np.ones((20, 6)), np.full((20, 6), value))
            self.assertEqual(cal.slope, bound)

    def test_walk_forward_training_and_separate_frozen_slopes(self):
        p = annual_panel()
        models = []
        results, summary = fit.walk(p, models.append)
        self.assertTrue(np.isnan(results[:4]).all())
        self.assertEqual([m["year"] for m in models], [2017, 2018])
        self.assertEqual([m["asof"] for m in models], ["2016-01-04", "2017-02-01"])
        self.assertEqual([s["chart_rows"] for s in summary], [3, 5])
        self.assertEqual([s["gamma_rows"] for s in summary], [1, 2])
        self.assertEqual([s["decisions"] for s in summary], [3, 2])
        self.assertEqual([s["book_decisions"] for s in summary], [2, 1])
        self.assertEqual(models[0]["chart"]["mean"], [1])
        self.assertEqual(models[1]["chart"]["mean"], [2.6])
        self.assertEqual(models[1]["options"]["mean"], [1.5, 2])
        self.assertEqual(models[0]["chart_slope"], 0.5)
        self.assertEqual(models[0]["combined_slope"], 0.5)
        chart = results[4, 0, 0]
        combined = results[4, 1, 1]
        self.assertGreater(chart, 0)
        self.assertGreater(combined, 0)
        # In 2017 the chart chose long each time. The combined expert chose
        # short with a book and long otherwise. The final short is unresolved.
        self.assertAlmostEqual(models[1]["chart_slope"], (12.5 + 11 * chart) / (25 + 3 * chart**2))
        self.assertAlmostEqual(
            models[1]["combined_slope"],
            (12.5 - 2 * combined + 6 * chart) / (25 + combined**2 + chart**2),
        )
        changed = []
        p.outcomes[7:] = 500
        p.chart[8] = 1000
        p.gamma[8] = -1000
        again, _ = fit.walk(p, changed.append)
        self.assertEqual(models, changed)
        np.testing.assert_array_equal(results[:8], again[:8])

    def test_json_replay_blending_and_fallback(self):
        p = annual_panel()
        models = []
        results, _ = fit.walk(p, models.append)
        model = json.loads(json.dumps(models[-1], allow_nan=False))
        self.assertEqual(model["schema"], p.schema)
        chart, gamma = p.chart[-2:], p.gamma[-2:]
        raw, both, base, integrated = fit.score(model, chart, gamma)
        np.testing.assert_allclose(np.stack([raw, both, base, integrated], axis=1), results[-2:])
        options = fit.score_one(model["options"], np.c_[chart[1:], gamma[1:]])
        np.testing.assert_allclose(both[1], (raw[1] + options[0]) / 2)
        np.testing.assert_allclose(base, raw * model["chart_slope"])
        np.testing.assert_allclose(integrated[1], both[1] * model["combined_slope"])
        np.testing.assert_array_equal(integrated[0], base[0])
        np.testing.assert_array_equal(both[0], raw[0])
        with self.assertRaises(ValueError):
            fit.score(model, chart, np.c_[gamma, np.ones(2)])
        with self.assertRaises(ValueError):
            fit.score(dict(model, version="other"), chart, gamma)
        with self.assertRaises(ValueError):
            fit.score(model, chart * np.nan, gamma)

    def test_invalid_annual_support_and_incomplete_training_rows(self):
        p = annual_panel()
        with self.assertRaises(ValueError):
            fit.fit_one(p.chart, p.outcomes)
        p.dates = p.dates[::-1]
        with self.assertRaises(ValueError):
            fit.walk(p)
        p = annual_panel()
        p.has_book[:4] = False
        p.gamma[:4] = np.nan
        with self.assertRaises(ValueError):
            fit.walk(p)
