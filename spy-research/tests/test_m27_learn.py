"""Paired utility learning using only synthetic states and payoffs."""

import json
import unittest
from datetime import date, timedelta
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "threadpoolctl"))
if RESEARCH:
    import numpy as np

    from quant import m27_learn as m


def _day(i):
    return (date(2020, 1, 1) + timedelta(days=i)).isoformat()


def _sample(i=0, mode="entry", qty=1):
    stage = "entry" if mode == "entry" else "review"
    return m.Sample(
        _day(i), 57000, stage, (0.0,) * len(m.STATES[stage]), 1, 1, qty, 12, 0, mode, 9, 8, 7
    )


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    def test_day_weighted_pooled_ridge_matches_augmented_least_squares(self):
        rows, raw, labels, weights = [], [], [], []
        for i in range(10):
            for j in range(1 + i):
                d, side, q, r = (-1) ** i, (-1) ** j, 1 + j % 3, 12 + i
                x = (i / 10, j / 10) + (0.0,) * (len(m.ENTRY) - 2)
                p = -(i % 2)
                t = _sample(i, qty=q)._replace(
                    x=x, d=d, side=side, pnl=p * 15000, r=r, direct=i - j, joint=i + j
                )
                a = side * d
                base = [a, np.log2(r / 12), q, p, q * (r / 12) ** 2, p * a]
                raw.append([*x, *base, *(a * v for v in x)])
                labels.append([t.direct / q + 3.72, t.joint / q + 3.72])
                weights.append(1 / (1 + i))
                rows.append(t)
        raw, weights = np.array(raw), np.array(weights)
        mu = np.average(raw, weights=weights, axis=0)
        sd = np.sqrt(np.average((raw - mu) ** 2, weights=weights, axis=0))
        x = np.clip((raw - mu) / np.maximum(sd, 0.25), -4, 4)
        x = np.column_stack((np.ones(len(x)), x))
        k = x.shape[1]
        matrix = np.vstack([np.sqrt(weights[:, None]) * x, np.sqrt(200) * np.eye(k)])
        y = np.vstack([np.sqrt(weights[:, None]) * labels, np.zeros((k, 2))])
        expected = np.linalg.lstsq(matrix, y, rcond=None)[0]
        model = m.fit(rows).export()["entry"]
        self.assertEqual((model["dates"], model["n"]), (10, 55))
        np.testing.assert_allclose(model["center"], mu, atol=1e-12)
        np.testing.assert_allclose(
            np.vstack([model["intercept"], model["coef"]]), expected, atol=1e-12
        )
        # Repeating the entire first session cannot give it extra influence.
        duplicate = m.fit(rows + rows[:1] * 150).export()["entry"]
        np.testing.assert_allclose(model["coef"], duplicate["coef"], atol=1e-12)

    def test_model_cannot_earn_by_blocking_a_worse_entry(self):
        rows = [_sample(i)._replace(direct=-4, local=-4, joint=40) for i in range(200)]
        actor = m.fit(rows)
        call = rows[0].x, 1, 12, 0, 1
        _, _, direct, delta = actor.entry_scores(*call)[0]
        self.assertLess(direct, 0)
        self.assertGreater(delta, 0)
        self.assertEqual(actor.propose(*call), (0, 0))
        self.assertEqual(actor.export()["entry"]["dates_suffix_changes"], 200)
        rows = [t._replace(direct=20, local=16, joint=-3) for t in rows]
        joint, local = m.fit(rows), m.fit(rows, joint=False)
        self.assertEqual(joint.propose(*call), (0, 0))
        self.assertEqual(local.propose(*call), (1, 1))
        self.assertEqual(joint.entry_scores(*call)[0][2], local.entry_scores(*call)[0][2])
        self.assertEqual(local.propose(*call[:-1], 0), (0, 0))

    def test_no_support_cash_prior_and_flatten(self):
        actor = m.fit([])
        e, v = _sample(), _sample(mode="trail")
        self.assertEqual(actor.entry_scores(e.x, 1, 12, 0, 1)[0], (1, 1, -3.72, -3.72))
        self.assertEqual(actor.propose(e.x, -1, 12, 0, 3), (0, 0))
        self.assertEqual(actor.manage(v.x, -1, 1, 3, 12, -400), "flat")

    def test_management_utility_split_units_and_choice(self):
        # Three contracts entered. Only two continue in the split branch.
        rows = [
            _sample(i, mode, 3)._replace(direct=-6, joint=80 if mode == "split" else -2)
            for i in range(200)
            for mode in m.MODES
        ]
        actor = m.fit(rows)
        x = rows[0].x
        self.assertEqual(actor.manage(x, 1, 1, 3, 12, 0), "split")
        self.assertEqual(
            [k for k, *_ in actor.review_scores(x, 1, 1, 1, 12, 0)], ["trail", "static"]
        )
        # With one constant training row per day, the penalized intercept halves the
        # per-runner forecasts. Undoing the scaling restores aggregate position USD.
        split = m.fit(rows[2::3])
        mode, direct, delta = split.review_scores(x, 1, 1, 3, 12, 0)[-1]
        self.assertEqual(mode, "split")
        self.assertAlmostEqual(direct, -3)
        self.assertAlmostEqual(delta, 40)

    def test_portable_prefix_only_replay_and_tail_clipping(self):
        rows = [
            _sample(i, mode, q)._replace(
                direct=q * 30, joint=q * 25, pnl=-(i % 2) * 15000, side=(-1) ** i
            )
            for i in range(200)
            for mode in ("entry", "trail", "static")
            for q in (1, 2, 3)
        ]
        trained = m.fit(rows)
        data = json.loads(json.dumps(trained.export(), allow_nan=False))
        actor = m.restore(data)
        self.assertEqual(actor.export(), trained.export())
        x = rows[0].x
        for pnl, clipped in ((30050, 0), (-22000, -15000)):
            self.assertEqual(
                trained.entry_scores(x, 1, 12, pnl, 3),
                actor.entry_scores(x, 1, 12, clipped, 3),
            )
        self.assertEqual(actor.propose(x, -1, 12, 0, 2), (-1, 2))
        data["entry"]["scale"][0] = 0
        with self.assertRaises(ValueError):
            m.restore(data)
        self.assertEqual(actor.export(), trained.export())

    def test_invalid_action_observation_or_outcome(self):
        t = _sample()
        for row in (
            t._replace(s=83000),
            t._replace(r=0),
            t._replace(day="2023-02-29"),
            t._replace(x=(1,)),
            t._replace(stage="exit"),
            t._replace(qty=4),
            t._replace(mode="static"),
            t._replace(joint=np.nan),
            _sample(mode="split"),
        ):
            with self.assertRaises(ValueError):
                m.fit([row])
        with self.assertRaises(ValueError):
            m.fit([]).propose(t.x, t.d, t.r, 0, 4)
