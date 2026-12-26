"""Decision-time separation of inputs from later outcomes in the portable replay."""

import unittest
from importlib.util import find_spec

if find_spec("pandas"):
    import pandas as pd

    from quant import m27_state as state


@unittest.skipUnless(find_spec("pandas"), "research dependencies required")
class StateTests(unittest.TestCase):
    def setUp(self):
        self.e = pd.DataFrame(
            [
                dict(
                    date="2022-05-05",
                    s=55900,
                    d=1,
                    level_tick=16000,
                    band=3,
                    r=12,
                    kind="pre",
                    freeze_s=55800,
                    phase="sweep",
                    future_price=16535,
                )
            ]
        )
        self.p = self.e[["date", "s"]].assign(
            touch_s=56000,
            delay=6,
            side=1,
            m_elapsed=94,
            m_fill_slip=0,
            m_adverse=0.2,
            m_efficiency=0.5,
            m_gain=1.2,
            m_recent=0.6,
            net_cents=500,
        )
        self.req = state.requests(self.e, self.p)
        self.market = pd.DataFrame(0.0, index=self.req.index, columns=state.FEATURES)
        self.frame = state.assemble(self.req, self.market)

    def test_flat_cannot_see_later_path(self):
        original = state.pack(self.req, self.frame)
        self.assertEqual(list(map(len, original.values())), [25, 31])
        other = state.requests(
            self.e.assign(future_price=7500),
            self.p.assign(touch_s=56050, m_elapsed=144, net_cents=-900),
        )
        alt = state.assemble(other, self.market.assign(realized_net=-900))
        alt.loc[1, "x_body"] = 2.5
        changed = state.pack(other, alt)
        first, review = original
        self.assertEqual(original[first], changed[first])
        self.assertNotEqual(original[review], changed[review])
        only = state.requests(self.e, self.p.assign(touch_s=None))
        flat = state.assemble(only, self.market.iloc[:1])
        self.assertEqual(state.pack(only, flat), {first: original[first]})

    def test_boundary_and_replay_checks(self):
        for second in (55906, 57700):
            with self.assertRaisesRegex(ValueError, "exposure"):
                state.requests(self.e, self.p.assign(touch_s=second))
        with self.assertRaisesRegex(ValueError, "out of order"):
            state.assemble(self.req, self.market.iloc[::-1])
        for altered in (
            self.frame.assign(net_cents=1200),
            self.frame.assign(response=1.0),
            self.frame.assign(at=55910),
            self.frame.assign(m_gain=1.0),
            self.frame.assign(x_open=float("nan")),
        ):
            with self.assertRaises(ValueError):
                state.pack(self.req, altered)
