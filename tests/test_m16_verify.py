"""Synthetic tampering and settlement checks for the V16 scalar replay."""

import unittest

from quant import m16_verify_inputs as ml
from quant.m16_verify_cash import pace, route, vetoed


class PriorFits(unittest.TestCase):
    def test_tree_structure(self):
        tree = [[0, 1, 1, 2], [-0.1], [0.01]]
        self.assertEqual(ml.verify_tree(tree, 1), {1, 2})
        with self.assertRaisesRegex(ValueError, "feature index"):
            ml.verify_tree(tree, 0)
        with self.assertRaisesRegex(ValueError, "malformed tree"):
            ml.verify_tree([[0, 1, 1, 0], [0]], 1)
        with self.assertRaisesRegex(ValueError, "tree depth"):
            ml.verify_tree([[0], [0]], 1)

    def test_regularized_gradient_and_threshold(self):
        sample = [("2020-02-03", (x,), x) for x in (-1, 1) for _ in range(200)]
        trees = []
        fitted = 0
        for _ in range(32):
            change = 0.05 * 200 * (1 - fitted) / 300
            trees.append([[0, 0, 1, 2], [-change], [change]])
            fitted += change
        fit = dict(n=400, first="2020-02-03", latest="2020-02-03", trees=trees, base=0)
        predicted, err = ml.fit_score(fit, 1, sample, [(0,), (1,)], False)
        self.assertEqual(predicted, [-fitted, fitted])
        self.assertLess(err, 1e-12)
        trees[8][1][0] += 0.00001
        with self.assertRaisesRegex(ValueError, "prior leaf update"):
            ml.fit_score(fit, 1, sample, [], False)

    def test_label_support(self):
        r = dict(
            n_split_reason="time",
            n_gross=20,
            n_entry=5000,
            b=4,
            wide_n_follow_gross=30,
            wide_n_fade_gross=-10,
            q_result="expiry",
        )
        self.assertEqual(
            ml.targets(r), dict(early_direction=1, wide_common=0.5, wide_direction=1, reject=0)
        )
        r.update(n_split_reason="unresolved", wide_n_follow_gross=None, q_result="unknown")
        self.assertTrue(all(x is None for x in ml.targets(r).values()))

    def test_context_embargo_and_missingness(self):
        r = dict(date="2025-05-05", s=60000, pivot_s=59000, **dict.fromkeys(ml.PEERS, 0))
        a = dict(
            peer_s=59994,
            start_1m=59934,
            start_5m=59694,
            pivot_s=59000,
            volume_m=998,
            pivot_m=982,
            nq_age=5,
            rty_age=-1,
            vix_age=-1,
            **{k + "_ok": 0 for k in ml.PEERS},
        )
        ml.check_context(r, a)
        with self.assertRaisesRegex(ValueError, "information clock"):
            ml.check_context(r, dict(a, peer_s=59995))
        with self.assertRaisesRegex(ValueError, "unavailable measurement"):
            ml.check_context(dict(r, c_nq_1m=1), a)
        with self.assertRaisesRegex(ValueError, "peer freshness"):
            ml.check_context(r, dict(a, c_nq_1m_ok=1, nq_age=30))


class Cash(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(ml.trade(1, 2.72, -1), 0)
        self.assertEqual(ml.trade(4, 0, 1), 0)
        self.assertEqual(ml.trade(1, -2.73, -1), 1)
        self.assertFalse(vetoed(dict(geometry_reject=0.3, full_reject=0.3 + 1e-12)))

    def test_queue_and_gap(self):
        def proposal(t, forecast=5):
            return (
                dict(date="2021-01-04", s=t, d=1, n_entry_s=t + 6, n_entry=5000),
                1,
                forecast,
                2000,
            )

        pending = [proposal(t) for t in (100, 120, 130, 140)] + [proposal(100, 6)]

        def resolve(r, *_):
            return r["s"] + 10, 4995, ("time" if r["s"] == 100 else "gap"), r["s"] + 5

        log = list(route(pending, "v15", "normal", resolve))
        self.assertEqual([r["status"] for r in log], ["sent", "occupied", "sent", "halt", "halt"])
        self.assertEqual(log[0]["forecast"], 6)
        self.assertEqual(log[0]["cross_in_transit"], "True")
        self.assertEqual(log[2]["balance"], 29942.56)
        self.assertEqual(log[2]["risk"], 23.72)

    def test_majority_includes_inactive_days(self):
        days = ["2021-01-04", "2021-01-05"]
        self.assertFalse(pace(days, [{"date": days[0]}] * 3)["pass"])
        self.assertTrue(pace(days, [{"date": d} for d in days])["pass"])
