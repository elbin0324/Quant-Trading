"""The streaming portfolio must not replace an order on an overlapping signal."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

if find_spec("numpy"):
    from quant import m3_watch as watch


@unittest.skipUnless(
    find_spec("numpy") and find_spec("exchange_calendars"), "research dependencies"
)
class ClockTests(unittest.TestCase):
    def setUp(self):
        self.day = "2021-01-04"
        self.model = dict(variant="full", asof="2021-01-01", trained_through="2020-12-31")
        self.quote = (4000.0, 4100.0, 2000.0, 17.0, 30)

    def signal(self, s):
        return dict(
            s=s,
            mark=4000.0,
            family="magnet",
            side=1,
            level="test",
            price=4004.0,
            detail={},
            x={},
            plans=[
                dict(
                    plan="quick",
                    risk=10.0,
                    risk_pts=2.0,
                    reward_pts=2.0,
                    target=4002.0,
                    stop=3998.0,
                    horizon=120,
                )
            ],
        )

    def test_interleaved_signal_cannot_displace_pending_or_filled_order(self):
        m = watch.Monitor(self.day, self.model, activity=True)
        with (
            patch.object(
                m.engine,
                "tick",
                side_effect=[
                    self.signal(20),
                    self.signal(23),
                    None,
                    self.signal(29),
                    None,
                    self.signal(35),
                ],
            ),
            patch.object(
                watch, "score", return_value=dict(rank=-0.1, ranked=True, eligible=False, net=-1.0)
            ),
        ):
            self.assertTrue(m.tick(20, self.quote)["submitted_in_simulation"])
            self.assertNotIn("submitted_in_simulation", m.tick(23, self.quote))
            m.tick(26, self.quote)
            self.assertEqual(m.pending.entry_s, 26)
            self.assertNotIn("submitted_in_simulation", m.tick(29, self.quote))
            result = m.tick(32, (4002.25, *self.quote[1:]))["result"]
            self.assertEqual(result["reason"], "target")
            self.assertNotIn("submitted_in_simulation", m.tick(35, self.quote))
        self.assertEqual(len(m.rows), 1)
        self.assertEqual(m.rows[0]["s"], 20)
        self.assertEqual(m.limits.released, 332)

    def test_invalid_asof(self):
        for change in [dict(asof="2021-04-01"), dict(trained_through="2021-01-01")]:
            with self.assertRaises(ValueError):
                watch.Monitor(self.day, self.model | change)

    def test_idle_seconds_cannot_fill(self):
        m = watch.Monitor(self.day, self.model, activity=True)
        with (
            patch.object(m.engine, "tick", return_value=self.signal(30)),
            patch.object(
                watch, "score", return_value=dict(rank=-0.2, ranked=True, eligible=False, net=-2)
            ),
        ):
            m.tick(30, self.quote)
        for t in range(31, 42):
            m.tick(t)
        self.assertEqual(m.pending.entry_s, -1)
        self.assertEqual(m.tick(42, self.quote)["result"]["reason"], "cancel")
