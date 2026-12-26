"""Synthetic quote, forecasting, and snapshot tests. No market archive needed."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import peers
from .features import TIMES, Panel


def demo():
    rng = np.random.default_rng(2803)
    dates = np.busday_offset(np.datetime64("2023-10-02"), np.arange(120))
    dates = np.array([int(str(d).replace("-", "")) for d in dates])
    shape = (len(dates), len(TIMES))
    state = Panel(
        dates,
        TIMES,
        np.ones(shape, bool),
        np.full(shape, 300.0),
        np.ones(shape),
        {},
        {},
        rng.normal(0, 0.7, (*shape, 3, 2)),
    )
    quotes = np.exp(np.cumsum(rng.normal(0.0, 0.0005, (len(dates), 390, 4)), axis=1))
    raw = rng.normal(0, 0.05, (*shape, 2))
    return state, quotes, raw


def subset(state, idx):
    return replace(
        state,
        dates=state.dates[idx],
        valid=state.valid[idx],
        spot=state.spot[idx],
        risk=state.risk[idx],
        y=state.y[idx],
    )


class PeerTests(unittest.TestCase):
    def test_sample_arrival_and_staleness(self):
        times = peers.OPEN + np.array([45, 50, 60, 110, 120, 130])
        price = np.array([100.0, 101.0, 102.0, 103.0, 104.0, 105.0])
        snap = np.c_[times, price, price, price, price]
        quotes, present, _, _ = peers.minute_marks(snap)
        self.assertTrue(present[0])
        self.assertEqual(quotes[0, 0], 101.0)
        self.assertTrue(present[1])
        self.assertEqual(quotes[1, 0], 103.0)
        self.assertTrue(np.isnan(quotes[2:]).all())
        frozen = np.tile([300.0, 400.0, 500.0, 20.0], (200, 1))
        frozen[0] += 1.0
        rows = np.c_[peers.OPEN + np.arange(200) * 3, frozen]
        quotes, _, _, _ = peers.minute_marks(rows)
        self.assertTrue(np.isfinite(quotes[0]).all())
        self.assertTrue(np.isnan(quotes[1, :3]).all())
        self.assertTrue(np.isfinite(quotes[1, 3]))
        self.assertTrue(np.isnan(quotes[3]).all())

    def test_clock_alignment(self):
        times = peers.OPEN + np.arange(0, 390 * 60, 3)
        prices = np.c_[times, times + 2, times + 4, times + 6]
        snap = np.c_[times, prices]
        marks = peers.minute_marks(snap)[0]
        for lag in (1, 2, 5):
            obs = marks[TIMES - lag, 0]
            elapsed = peers.OPEN + (TIMES + 1) * 60 - obs
            self.assertTrue((elapsed >= 60 * lag + 1).all())
            self.assertTrue((elapsed <= 60 * lag + 4).all())
        with self.assertRaises(ValueError):
            peers.minute_marks(snap[::-1])

    def test_current_and_future_exclusions(self):
        p, q, raw = demo()
        original, slopes = peers.score(p, raw, q)
        # Later prices on t and all following clocks cannot change the
        # prediction at t. A wholly different set of same-day outcomes
        # cannot change today's coefficients.
        i, k = 68, 20
        altered = q.copy()
        altered[i, TIMES[k] :] *= 1.1
        altered[i + 1 :] = np.nan
        y = p.y.copy()
        y[i:] = 5.0
        trial, other = peers.score(replace(p, y=y), raw, altered)
        np.testing.assert_array_equal(original[:i], trial[:i])
        np.testing.assert_array_equal(original[i, : k + 1], trial[i, : k + 1])
        np.testing.assert_array_equal(slopes[: i + 1], other[: i + 1])
        np.testing.assert_array_equal(trial[i + 1 :], raw[i + 1 :])

    def test_roll_and_missing_fallback(self):
        dates = np.array([20240306, 20240307, 20240315, 20240318, 20240419])
        np.testing.assert_array_equal(peers.roll_window(dates), [False, True, True, False, False])
        p, q, raw = demo()
        adjusted, _ = peers.score(p, raw, q, mask_roll=True)
        mask = peers.roll_window(p.dates)
        np.testing.assert_array_equal(adjusted[mask], raw[mask])
        manual, _ = peers.score(p, raw, peers.exclude_roll(q, p.dates))
        np.testing.assert_array_equal(adjusted, manual)
        absent, _ = peers.score(p, raw, np.full_like(q, np.nan))
        np.testing.assert_array_equal(absent, raw)
        self.assertTrue(np.any(adjusted[~mask] != raw[~mask]))

    def test_resume(self):
        p, q, raw = demo()
        save = {}
        ref, slopes = peers.score(p, raw, q, mask_roll=True)
        old = slice(None, 72)
        new = slice(72, None)
        peers.score(subset(p, old), raw[old], q[old], snapshot=save, mask_roll=True)
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "peers.json"
            peers.save_state(file, save)
            state = peers.load_state(file)
        check, recent = peers.score(subset(p, new), raw[new], q[new], prior=state, mask_roll=True)
        np.testing.assert_allclose(check, ref[new], rtol=1e-10, atol=1e-10)
        np.testing.assert_allclose(recent, slopes[new], rtol=1e-10, atol=1e-10)
        idx = slice(72, 73)
        view = replace(subset(p, idx), y=None)
        once, _ = peers.score(view, raw[idx], q[idx], prior=state, mask_roll=True, learn=False)
        np.testing.assert_allclose(once, ref[idx], rtol=1e-10, atol=1e-10)
        with self.assertRaises(ValueError):
            peers.score(view, raw[idx], q[idx], prior=state, mask_roll=False, learn=False)
        with self.assertRaises(ValueError):
            peers.score(p, raw, q, prior=state, mask_roll=True)
        with self.assertRaises(ValueError):
            peers.score(view, raw[idx], q[idx], prior=state, mask_roll=True, learn=True)

    def test_residual_clipping_and_vix(self):
        _, q, _ = demo()
        f = peers.residuals(q, TIMES)
        self.assertFalse(f["vix_390"].any())
        self.assertTrue(np.any(f["nq_390"]))
        self.assertFalse(np.any(f["rty_30"][:10]))
        self.assertTrue(all((np.abs(x) <= 3.0).all() for x in f.values()))


if __name__ == "__main__":
    unittest.main()
