"""Check V14 grouped refits against literal payoff swaps and direct regression."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m14_learn as model
    from quant import m15_stats as stats
    from tests import test_m14_challenge as paths
    from tests.test_m14_learn import sample
    from tools import m13_challenge, m15_stats


def _trial(pool):
    """Slow reference. Retrain on the actual swapped table for each year."""
    scores = []
    for year in ("2021", "2025"):
        train = pool.loc[pool.date < year]
        use = pool.loc[pool.date.str.startswith(year) & pool.s.notna()].dropna(
            subset=model.OUTCOMES
        )
        fit, _ = model.fit_predict(train, use, year=year)
        risk = use.pts * 5
        gate = fit.signed_r.abs() * risk - 3.72 > 1e-12
        scores.append(
            use.assign(
                signed_r=fit.signed_r,
                market_r=fit.market_r,
                v14_side=np.where(gate, np.sign(fit.signed_r), 0),
            )
        )
    return pd.concat(scores)


def _metrics(a):
    y = (a.n_long_net - a.n_short_net) / (10 * a.pts)
    selected = a.loc[a.v14_side.ne(0)]
    loss = ((y - a.signed_r) ** 2).mean()
    realized = np.where(selected.v14_side == 1, selected.n_long_net, selected.n_short_net)
    return dict(
        vs_zero=loss - (y**2).mean(),
        vs_market=loss - ((y - a.market_r) ** 2).mean(),
        approved=len(selected),
        forecast=(selected.signed_r.abs() * selected.pts * 5 - 3.72).mean(),
        net=realized.mean() if len(realized) else np.nan,
        long_share=selected.v14_side.eq(1).mean(),
    )


@unittest.skipUnless(RESEARCH, "research dependencies")
class StatisticalAudit(unittest.TestCase):
    def test_precision_pooled_ratio_preserves_entry_clustering_and_idle_months(self):
        days = [f"2025-{month:02}-02" for month in range(1, 7)]
        dates = [days[0]] * 3 + [days[1], days[4]]
        pnl = [10, 10, 10, -2, -6]
        calendar = stats.Months(days)
        # The V13 and V14 reference resamples must still align by draw.
        original = m13_challenge.Months(days, pd.Series(dates))
        np.testing.assert_array_equal(calendar.counts, original.counts)
        result = stats.precision(calendar, dates, pnl)
        self.assertEqual(
            (result["sessions"], result["months"], result["scheduled_months"]), (3, 3, 6)
        )
        self.assertAlmostEqual(result["net"], 22 / 5)
        for key, counts in (("se_month", calendar.counts), ("se_3month", calendar.blocks)):
            np.testing.assert_array_equal(counts.sum(axis=1), 6)
            h, j, k = counts[:, [0, 1, 4]].T
            den = 3 * h + j + k
            means = (30 * h - 2 * j - 6 * k)[den > 0] / den[den > 0]
            self.assertAlmostEqual(result[key], means.std(ddof=1))
        self.assertAlmostEqual(result["mde80"], 2.801585218112968 * result["se_month"])
        self.assertAlmostEqual(
            result["row_equivalent"], np.var(pnl, ddof=1) / result["se_month"] ** 2
        )
        self.assertIsNone(stats.precision(calendar, [], [])["net_ci"])
        self.assertIsNone(stats.precision(calendar, dates[:3], pnl[:3])["se_month"])
        with self.assertRaises(ValueError):
            stats.precision(calendar, ["2025-01-01"], [0.0])
        with self.assertRaises(ValueError):
            stats.precision(calendar, dates, [np.nan] * len(pnl))

    def test_recenter_within_year_and_reweight_before_scoring(self):
        days = ["2021-01-02", "2021-02-25", "2022-01-14", "2022-03-30"]
        dates = [days[0], *days]
        frame = pd.DataFrame(dict(date=dates, trigger=[2, 3, 400, 1, 45]))
        w = stats.slot_weights(frame)
        np.testing.assert_array_equal(w, [0.5, 0.5, 1, 1, 1])
        x = np.array([1, 2, 6, -1, 4])
        y = np.array([1, -1, 1, 10, -3])
        calendar = stats.Months(days)
        result = stats.calibration(calendar, dates, x, y, weight=w)
        self.assertAlmostEqual(result["origin"], w @ (x * y) / (w @ x**2))
        for key, design in (
            ("centered", np.column_stack([x, np.ones(5)])),
            ("within_year", np.column_stack([x, np.ones(5), [0, 0, 0, 1, 1]])),
        ):
            coef = np.linalg.lstsq(design * np.sqrt(w[:, None]), y * np.sqrt(w), rcond=None)[0]
            self.assertAlmostEqual(result[key], coef[0])
            if key == "centered":
                self.assertAlmostEqual(result["intercept"], coef[1])
        excess = np.average((x - y) ** 2 - y**2, weights=w)
        self.assertAlmostEqual(result["vs_zero"], excess)
        self.assertAlmostEqual(
            result["annual_means_vs_zero"] + result["within_year_vs_zero"], excess
        )
        fixed = stats.calibration(calendar, dates, [1, 1, 1, 2, 2], y)
        self.assertIsNone(fixed["within_year"])
        self.assertIsNone(fixed["within_year_ci"])
        json.dumps(fixed, allow_nan=False)

    def test_compare_every_retrained_draw_with_literal_side_swaps(self):
        base, _ = sample()
        # Artificially magnify payoffs to exercise the fixed gate on a tiny history.
        base[model.OUTCOMES] *= 500
        pool = pd.concat(
            [
                base.assign(date=[f"{year}-01-02"] * 6 + [f"{year}-01-08"])
                for year in (2020, 2021, 2025)
            ],
            ignore_index=True,
        )
        forecasts = _trial(pool)
        fields = ["signed_r", "market_r", "v14_side"]
        pool[fields] = forecasts[fields]
        result, trials = stats.symmetry(pool, draws=5, seed=192)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["n"], 6)
        self.assertGreater(trials.approved.max(), 0)
        for block, keys in (("date", pool.date), ("month", pool.date.str[:7])):
            groups = sorted(set(keys))
            self.assertEqual(result[block]["groups"], len(groups))
            draws = np.random.default_rng(192).choice([-1, 1], size=(5, len(groups)))
            for i, signs in enumerate([np.ones(len(groups)), *draws]):
                flip = keys.map(dict(zip(groups, signs))) < 0
                changed = pool.copy()
                changed.loc[flip, model.OUTCOMES] = pool.loc[flip, model.OUTCOMES[::-1]].to_numpy()
                events = _trial(changed)
                for period, use in (("all", events), ("recent", events.loc[events.date >= "2025"])):
                    row = trials.loc[
                        trials.block.eq(block) & trials.draw.eq(i) & trials.period.eq(period)
                    ].iloc[0]
                    for name, expected in _metrics(use).items():
                        np.testing.assert_allclose(row[name], expected, atol=2e-10)
        damaged = pool.assign(signed_r=pool.signed_r + 1)
        with self.assertRaises(AssertionError):
            stats.symmetry(damaged, draws=1)

    def test_ledger_cancels_and_single_side_missing_are_counted_separately(self):
        offers = pd.DataFrame(
            [
                paths.offer(1, 0, 0),
                paths.offer(2, 12, np.nan),
                paths.offer(3, np.nan, -5),
                paths.offer(4, -12, 5, x=0.0),
            ]
        )
        for side in ("long", "short"):
            offers.loc[0, f"n_{side}_net"] = 0
            offers.loc[0, f"n_{side}_reason"] = "cancel"
        result = m15_stats.evaluate(offers, paths.ledger(offers), paths.DAYS)
        json.dumps(result, allow_nan=False)
        normal = result["normal"]["all"]
        self.assertEqual(normal["orders"], {"n": 3, "canceled": 1, "unresolved": 1})
        self.assertEqual(normal["fills"]["n"], 1)
        self.assertEqual(normal["approvals"]["n"], 2)
        self.assertEqual(normal["approvals"]["unresolved"], 1)
        self.assertEqual(result["calibration"]["normal"]["all"]["n"], 2)
        self.assertAlmostEqual(normal["fills"]["gross"], 12.0)
        self.assertAlmostEqual(normal["approvals"]["net"], (12 - 3.72) / 2)
        self.assertAlmostEqual(result["both"]["all"]["fills"]["net"], 6 - 6.22)
