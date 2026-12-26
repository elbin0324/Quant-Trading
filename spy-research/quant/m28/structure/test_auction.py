"""Deterministic auction timing, direction, participation and signal union controls."""

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..execution import Config, simulate
from .auction import record
from .combined import failure_orders, union

CFG = Config(position_risk=150.0, daily_risk=300.0)


def fixture():
    dates = np.array([20190102, 20190103])
    bars = np.zeros((len(dates), 390, 5))
    bars[:] = [100.0, 100.0, 100.0, 100.0, 1.0]
    # Exactly 30 old body midpoints, 5 beyond a lower edge, then 5 inside.
    bars[0, :15, :4] = 99.5
    bars[0, 15:30, :4] = 100.5
    bars[0, 30:35, :4] = 99.0
    # Reflect around 100, yielding an attempt above the upper edge.
    bars[1, :, :4] = 200.0 - bars[0, :, :4]
    valid = np.ones(bars.shape[:2], bool)
    data = dict(dates=dates, bars=bars, valid=valid)
    t = np.array([14, 34, 39, 44, 49, 54, 359, 364])
    p = SimpleNamespace(
        dates=dates,
        times=t,
        spot=bars[:, t, 3],
        valid=valid[:, t],
        risk=np.ones((len(dates), len(t))),
    )
    return data, p


class AuctionTests(unittest.TestCase):
    def test_two_windows_frozen_boundaries_and_reflection(self):
        data, p = fixture()
        z = record(data, p)
        for arr in z.values():
            np.testing.assert_array_equal(arr[:, :2], 0.0)
        np.testing.assert_array_equal(z["floor"][:, 2], 99.5)
        np.testing.assert_array_equal(z["ceiling"][:, 2], 100.5)
        np.testing.assert_array_equal(z["failed"][:, 2], [1.0, -1.0])
        np.testing.assert_array_equal(z["accepted"][:, 2], 0.0)
        data["bars"][0, 35:40, :4] = 99.0
        data["bars"][1, 35:40, :4] = 101.0
        another = record(data, p)
        np.testing.assert_array_equal(another["failed"][:, 2], 0.0)
        np.testing.assert_array_equal(another["accepted"][:, 2], [-1.0, 1.0])
        for key in ["floor", "ceiling"]:
            np.testing.assert_array_equal(z[key][:, 2], another[key][:, 2])

    def test_body_midpoint_and_close_have_to_clear_edge(self):
        data, p = fixture()
        data["bars"][0, 30:33, 0:2] = 100.0  # midpoint ties the edge
        data["bars"][1, 30:33, 2:4] = 100.5  # close ties the edge
        z = record(data, p)
        np.testing.assert_allclose(z["failed"][:, 2], [0.4, -0.4])
        data["bars"][0, 39, :4] = 100.6  # final close through opposite side
        self.assertEqual(record(data, p)["failed"][0, 2], 0.0)

    def test_volume_and_time_both_matter(self):
        data, p = fixture()
        # 80% of time, only 4/24 of volume. In the second case the volume
        # penalty affects the return interval instead of the excursion.
        data["bars"][0, 31, :] = [100.0, 100.0, 100.0, 100.0, 20.0]
        data["bars"][1, 36, :] = [101.0, 101.0, 101.0, 101.0, 20.0]
        z = record(data, p)
        np.testing.assert_allclose(z["failed"][:, 2], [1 / 6, -1 / 6])
        np.testing.assert_allclose(z["time_failed"][:, 2], [0.8, -0.8])
        # Weighted reference changes despite identical prices.
        data["bars"][0, 3, 4] = 100.0
        self.assertEqual(record(data, p)["ceiling"][0, 2], 99.5)

    def test_joint_breadth_and_clearance(self):
        data, p = fixture()
        # 60% breadth and .30R clearance give .45, while full participation
        # with the same clearance gives .75.
        data["bars"][0, 30:32, :4] = 100.0
        data["bars"][0, 39, :4] = 99.8
        data["bars"][1, 39, :4] = 100.2
        z = record(data, p)
        np.testing.assert_allclose(z["failed"][:, 2], [0.45, -0.75])
        f = failure_orders(p, z, CFG)
        self.assertEqual(f[f.t == 39].side.tolist(), [-1])

    def test_no_future_observations_or_invalid_opportunities(self):
        data, p = fixture()
        z = record(data, p)
        data["bars"][0, 40:, :4] = 200.0
        data["bars"][0, 40:, 4] = 1e6
        data["bars"][1, :, :4] = 300.0
        changed = record(data, p)
        for key, x in z.items():
            np.testing.assert_array_equal(changed[key][0, :3], x[0, :3])
        p.valid[0, 2] = False
        for arr in record(data, p).values():
            self.assertEqual(arr[0, 2], 0.0)

    def test_tie_priority_veto_cutoff_and_cost(self):
        data, p = fixture()
        x = np.array(
            [
                [1.0, 1.0, 0.60, -1.0, 0.59, -1.0, 1.0, -1.0],
                [1.0, 1.0, -0.6, 1.0, 0.59, 1.0, -1.0, 1.0],
            ],
            dtype=np.float32,
        )
        p.valid[:, 3] = False
        p.risk[1, 5] = 0.01
        f = failure_orders(p, {"failed": x}, CFG)
        self.assertEqual(
            f[["day", "t"]].values.tolist(), [[0, 39], [0, 54], [0, 359], [1, 39], [1, 359]]
        )
        model = pd.DataFrame(dict(day=[0], t=[39], side=[-1], risk=[1.0], hold=[390]))
        ctl = {f"exit_{side}": np.zeros_like(data["valid"]) for side in ("long", "short")}
        ctl["exit_short"][1, 39] = True
        ctl["exit_long"][0, 359] = True
        saved = union(p, model, ctl, f, avoid_opposite=True)
        self.assertEqual(saved.kind.tolist(), ["model", "auction", "auction"])
        self.assertEqual(saved.t.tolist(), [39, 54, 359])
        self.assertEqual(saved.side.tolist(), [-1, -1, -1])
        self.assertEqual(len(union(p, model, ctl, f)), 5)
        self.assertEqual(len(f), 5)
        self.assertNotIn("kind", model)

    def test_signal_exit_wait_and_hard_stop(self):
        data, p = fixture()
        z = record(data, p)
        f = failure_orders(p, z, CFG)
        f = f[f.t == 39].reset_index(drop=True)
        ctl = {f"exit_{side}": np.zeros_like(data["valid"]) for side in ("long", "short")}
        for key in ctl:
            ctl[key][:, 44] = True
        out = simulate(data, f, CFG, ctl)
        self.assertEqual(out.trades.entry_t.tolist(), [41, 41])
        self.assertEqual(out.trades.exit_t.tolist(), [46, 46])
        self.assertEqual(out.trades.reason.tolist(), ["signal", "signal"])
        data["bars"][0, 45, :4] = 98.0
        data["bars"][1, 45, :4] = 102.0
        out = simulate(data, f, CFG, ctl)
        self.assertEqual(out.trades.exit_t.tolist(), [45, 45])
        self.assertEqual(out.trades.reason.tolist(), ["stop", "stop"])


if __name__ == "__main__":
    unittest.main()
