"""Synthetic checks of the two orientations, temporal blocks and JSON scorer."""

import json
import unittest
from importlib.util import find_spec
from itertools import product

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn"))

if RESEARCH:
    import numpy as np
    import pandas as pd
    from sklearn.tree import DecisionTreeRegressor

    from quant import m7_ml as m


def sample():
    # Every calendar month contains the entire factorial design several times.
    levels = list(product((-1.0, 1.0), repeat=4))
    x = pd.DataFrame(levels * 144, columns=["z_d", "x_strength", "r_move", "m_peer"])
    d, strength, reaction, peer = x.to_numpy().T
    y = d * reaction * np.where(strength > 0, 1, -0.5) + 0.4 * peer
    days = np.repeat(pd.date_range("2020-01-01", periods=12, freq="MS"), len(x) // 12)
    return x, y, np.ones(len(x)), days.strftime("%Y-%m-%d").to_numpy()


@unittest.skipUnless(RESEARCH, "requires research extra")
class MonthForest(unittest.TestCase):
    def test_opposite_reactions_and_absolute_move(self):
        x, y, w, dates = sample()
        model = m.fit(x, y, w, dates)
        self.assertEqual(model["trained_through"], "2020-12-01")
        self.assertEqual(model["approach"]["features"], ["r_move", "x_strength", "z_d"])
        self.assertEqual(model["absolute"]["features"], ["m_peer", "x_strength", "z_d"])
        a = x.iloc[:16]
        scores = m.predict(model, a)
        # Reversing the reaction reverses the approach term. Its response to
        # +1 switches sign at low strength, in either approach direction.
        flip = m.predict(model, a.assign(r_move=-a.r_move))
        effect = (scores - flip) * a.z_d * a.r_move
        self.assertTrue((effect[a.x_strength > 0] > 0.5).all())
        self.assertTrue((effect[a.x_strength < 0] < -0.2).all())
        # The absolute move retains its own direction even on the other approach.
        peer = m.predict(model, a.assign(m_peer=-a.m_peer))
        self.assertTrue(((scores - peer) * a.m_peer > 0.2).all())

    def test_empty_leaf_and_uncapped_estimation_payoffs(self):
        # January only visits the left leaf. February supplies both sides of
        # the split and never contributes a leaf mean when it grows a tree.
        signal = np.repeat([-1.0, -1.0, 1.0], [128, 64, 64])
        x = pd.DataFrame(dict(z_d=1, r_move=signal, m_signal=signal))
        dates = np.repeat(["2020-01-31", "2020-02-01", "2020-02-02"], [128, 64, 64])
        y = np.r_[np.full(64, -7.0), np.full(64, 2.0), signal[128:]]
        w = np.r_[np.full(64, 3.0), np.ones(192)]
        model = m.fit(x, y, w, dates)
        for key in ("approach", "absolute"):
            trees = model[key]["trees"]
            self.assertEqual(len(trees), 48)
            self.assertEqual({tuple(t["discovery"]) for t in trees}, {("2020-01",), ("2020-02",)})
            for tree in trees:
                if tree["discovery"] == ["2020-01"]:
                    self.assertEqual(tree["value"], [0.0])
                else:
                    expected = np.average(y[:128], weights=w[:128]) / 1.01
                    np.testing.assert_allclose(tree["value"], [0, expected, 0], atol=1e-12)

    def test_rebuild_split_search_and_independent_leaf_payoffs(self):
        x, _, _, dates = sample()
        rng = np.random.default_rng(77)
        x["r_move"] = rng.normal(size=len(x))
        y = rng.normal(size=len(x))
        w = rng.uniform(0.1, 1.0, size=len(x))
        model = m.fit(x, y, w, dates)
        month = dates.astype("datetime64[M]").astype(str)
        for key, response in (("approach", y * x.z_d.to_numpy()), ("absolute", y)):
            view = model[key]
            a = x[view["features"]].to_numpy(np.float32)
            t = view["trees"][3]
            self.assertEqual(len(set(t["discovery"])), 6)
            grow = np.isin(month, t["discovery"])
            reg = DecisionTreeRegressor(
                max_depth=5,
                max_features=a.shape[1],
                min_samples_leaf=32,
                min_weight_fraction_leaf=0.01,
                random_state=t["seed"],
            ).fit(a[grow], response[grow], sample_weight=w[grow])
            np.testing.assert_array_equal(reg.tree_.feature, t["feature"])
            np.testing.assert_array_equal(reg.tree_.threshold, t["threshold"])
            leaf = reg.apply(a)
            expected = np.empty(len(x))
            for j in np.unique(leaf):
                use = ~grow & (leaf == j)
                total = np.sum(w[use] * response[use])
                expected[leaf == j] = total / (w[use].sum() + 0.01 * w[~grow].sum())
            np.testing.assert_allclose(m._scores(t, a, np.arange(len(a))), expected, atol=1e-12)

    def test_deterministic_replay_and_isolation(self):
        x, y, w, dates = sample()
        model = m.fit(x, y, w, dates)
        dirty = x.assign(x_side=np.nan, x_direction=7, gross="future", exit_s=np.inf)
        rebuilt = m.fit(dirty[dirty.columns[::-1]], y, w, dates)
        restored = json.loads(json.dumps(model, allow_nan=False))
        self.assertEqual(restored, rebuilt)
        expected = m.predict(model, x.iloc[:16])
        query = dirty.iloc[[4, 10, 7, 0, 10]].copy()
        query.index = [0] * len(query)
        np.testing.assert_array_equal(m.predict(restored, query), expected[[4, 10, 7, 0, 10]])
        query.iloc[1:, :4] = 1
        self.assertEqual(m.predict(restored, query)[0], expected[4])
        self.assertEqual(m.predict(restored, query.iloc[:1])[0], expected[4])
        self.assertEqual(m.predict(model, x.iloc[:0]).shape, (0,))

    def test_requires_history_and_valid_predictors(self):
        x, y, w, dates = sample()
        for bad in (
            (x, y, w, dates[::-1]),
            (x, y, w, np.full_like(dates, dates[0])),
            (x, y[:-1], w, dates),
            (x, y * np.nan, w, dates),
            (x, y, np.zeros_like(w), dates),
            (x, y, w * np.inf, dates),
            (x.assign(z_d=0), y, w, dates),
            (x.assign(r_move=np.inf), y, w, dates),
            (x.rename(columns={"r_move": "z_d"}), y, w, dates),
        ):
            with self.assertRaises(ValueError):
                m.fit(*bad)
        model = m.fit(x, y, w, dates)
        for bad in (x.drop(columns="m_peer"), x.assign(z_d=np.nan), x.assign(m_peer=np.inf)):
            with self.assertRaises(ValueError):
                m.predict(model, bad)
