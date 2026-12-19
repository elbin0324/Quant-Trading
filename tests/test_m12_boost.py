"""Paired reconstruction and historical continuation labels for the exploratory fit."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits

    from quant import m12_boost as m
    from tests.test_m12_learn import sample


@unittest.skipUnless(RESEARCH, "research dependencies")
class BoostedSwingEntry(unittest.TestCase):
    def setUp(self):
        self.enterContext(threadpool_limits(1))

    def test_constant_payoffs_reconstruct_both_orientations_without_cap(self):
        p = sample()
        p.loc[p.stage == 1, m.OUTCOMES] = [200 - m.COST, -80 - m.COST]
        p.loc[p.date >= "2021", "d"] = -1
        q, audit = m.fit_predict(p)
        self.assertTrue(q.index.equals(p.index))
        now, later = q.iloc[24::2], q.iloc[25::2]
        np.testing.assert_allclose(later.p_short, 200 - m.COST)
        np.testing.assert_allclose(later.p_long, -80 - m.COST)
        np.testing.assert_allclose(now.p_wait, 200 - m.COST)
        self.assertTrue(now.wait.all())
        self.assertFalse(now.v12_side.any())
        self.assertTrue(later.v12_side.eq(-1).all())
        self.assertTrue(now.train_n.eq(12).all() and now.wait_n.eq(6).all())
        seed = audit["seed_record"]
        self.assertEqual(seed["selected"], 6)
        self.assertAlmostEqual(seed["training_net"], 6 * (200 - m.COST))
        self.assertEqual(seed["selected_dates"], 6)
        for fit in json.loads(json.dumps(audit, allow_nan=False))["fits"]:
            self.assertLess(fit["latest"], fit["cutoff"])

    def test_frozen_recheck_labels_cannot_receive_better_realized_side(self):
        p = sample()
        later = (p.date >= "2020-07") & (p.date < "2021") & (p.stage == 1)
        p.loc[later, m.OUTCOMES] = [-20.0, 50.0]
        q, audit = m.fit_predict(p)
        self.assertTrue(q.loc[later].trade_side.eq(1).all())
        self.assertTrue(q.iloc[25::2].trade_side.eq(-1).all())
        self.assertEqual(audit["seed_record"]["net"], -120)
        np.testing.assert_allclose(q.iloc[24::2].p_wait, -20)
        self.assertFalse(q.wait.any() or q.v12_side.any())

    def test_abstention_cancellation_no_check_and_unresolved(self):
        p = sample(4)
        seed = (p.date >= "2020-07") & (p.date < "2021") & (p.stage == 1)
        p.loc[seed & (p.s == 0), m.OUTCOMES] = 0
        p.loc[seed & (p.s == 1), "n_long_net"] = np.nan
        p.loc[seed & (p.s == 2), "n_short_net"] = np.nan
        p = p.loc[~(seed & (p.s == 3))]
        q, audit = m.fit_predict(p)
        h = audit["seed_record"]
        self.assertEqual(h["parents"], 24)
        self.assertEqual(h["rechecks"], 18)
        self.assertEqual(h["selected"], 18)
        self.assertEqual(h["cancelled"], 6)
        self.assertEqual(h["unresolved"], 6)
        self.assertEqual(h["nonzero"], 6)
        now = q.loc[(p.date >= "2021") & (p.stage == 0)]
        self.assertTrue(now.wait_n.eq(18).all())
        np.testing.assert_allclose(now.p_wait, (50 - m.COST) / 3)
        p.loc[p.date < "2020-07", m.OUTCOMES] = -m.COST
        q, audit = m.fit_predict(p)
        self.assertEqual(audit["seed_record"]["selected"], 0)
        self.assertTrue(q.loc[now.index].wait_n.eq(24).all())
        self.assertFalse(q.loc[now.index].p_wait.any())

    def test_extra_rows_and_unobserved_labels_cannot_leak(self):
        p = sample()
        original, _ = m.fit_predict(p)
        p.loc[p.date >= "2021", m.OUTCOMES] = np.nan
        extra = p.assign(n_short_net=1e6, n_long_net=-1e5)
        q, audit = m.fit_predict(p, extra)
        for result in (q.iloc[: len(p)], q.iloc[len(p) :]):
            pd.testing.assert_frame_equal(original, result, check_exact=True)
        for fit in audit["fits"]:
            self.assertEqual(fit["scored"], 2 * fit["extra_scored"])

    def test_seed_audit_preserves_realized_payoffs_when_reporting_clipped_labels(self):
        p = sample()
        p.loc[p.stage == 1, m.OUTCOMES] = [200 - m.COST, -20]
        q, _ = m.fit_predict(p)
        h = m.seed_record(p, q, cap=4)
        self.assertAlmostEqual(h["net"], 6 * (200 - m.COST))
        self.assertAlmostEqual(h["training_net"], 6 * (100 - m.COST))
        with self.assertRaises(ValueError):
            m.seed_record(p, q.iloc[::-1], cap=None)
