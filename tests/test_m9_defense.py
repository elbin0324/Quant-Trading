"""Check the adverse move clock, pending orders and prior-year estimates."""

from importlib.util import find_spec
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))

if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m9_exit
    from tools import m9_defense as replay


def path(moves, side=1, times=None, delay=6):
    t = np.arange(len(moves)) * 3 if times is None else np.asarray(times)
    p = 5000 + side * np.asarray(moves, float)
    row = SimpleNamespace(
        date="2024-09-19",
        s=0,
        trigger=0,
        trigger_mark=5000,
        lo=4999.5,
        hi=5000.5,
        atr=1,
        z_pts=6,
        side=side,
    )
    runner = m9_exit.replay(t, p, row, delay)["runner"]
    j, early = replay.checkpoint(t, p, row, runner, delay)
    return None if j is None else int(t[j]), early, runner


@skipUnless(RESEARCH, "research dependencies")
class Checkpoint(TestCase):
    def test_first_breach_and_irrevocable_exit(self):
        for side in (-1, 1):
            now, early, runner = path([0, 0, 0, 1, -1.75, -2, 2, -3, -4, -5], side)
            self.assertEqual(
                (now, early["reason"], early["exit_s"], early["gross"]), (15, "reduce", 18, 10)
            )
            self.assertEqual((runner["exit_s"], runner["gross"]), (27, -25))
            self.assertEqual(path([0, 0, 0, 1, -1.75, -2, 2, 10], side)[1], early)
            self.assertEqual(path([0, 0, 0, 1, -1.75, -2], side)[0], now)

    def test_original_stop_and_cancel_precede_checkpoint(self):
        for moves in ([0, 0, 0, -4, -3, -2], [0, 0, 0, -8, -2], [0, 0]):
            now, early, runner = path(moves)
            self.assertIsNone(now)
            self.assertEqual(early, runner)

    def test_later_stop_only_affects_remaining_contract(self):
        now, early, runner = path([0, 0, 0, 0, 0, -2, -5, -4, 1], delay=12)
        self.assertEqual((now, early["exit_s"], runner["exit_s"]), (15, 21, 24))
        self.assertEqual((early["gross"], runner["gross"]), (-20, 5))

    def test_gap_jump_and_stale(self):
        now, early, runner = path([0, 0, 0, -2, -3], times=[0, 3, 6, 9, 23])
        self.assertEqual((now, early["reason"], early["exit_s"]), (9, "gap", 23))
        self.assertEqual(early["gross"], runner["gross"])
        for moves in ([0, 0, 0, -30], [0] * 64 + [-2, 0]):
            now, early, _ = path(moves)
            self.assertEqual((now, early["reason"]), (None, "gap"))
        self.assertEqual(path([0, 0, 0, -2])[1]["reason"], "unresolved")

    def test_deadline_and_tie(self):
        times = np.arange(0, 5409, 3)
        for offset, kind in [(0, "reduce"), (1, "time")]:
            t = times.copy()
            t[-2] += offset
            p = np.where(t % 6, 0.25, 0)
            p[-2] = -2
            now, early, _ = path(p, times=t)
            self.assertEqual((now, early["reason"], early["exit_s"]), (5403 + offset, kind, 5406))


@skipUnless(RESEARCH, "research dependencies")
class Learning(TestCase):
    def test_trains_only_on_earlier_ordinary_dates_and_equal_weights(self):
        dates = [f"2021-05-{i:02d}" for i in range(1, 21)]
        # Repeating one session four times must not multiply its weight.
        m = pd.DataFrame(
            dict(
                date=dates + [dates[0]] * 3 + [dates[1], "2022-01-10"],
                scenario=["normal"] * 23 + ["both", "normal"],
                delta=[20] + [0] * 19 + [20] * 3 + [5000, 9000],
                width=4,
            )
        )
        x = pd.DataFrame(dict(constant=np.ones(len(m))))
        s, fit = replay.fit_predict(x, m)
        self.assertTrue((s[:-1] == 0).all())
        self.assertAlmostEqual(s.iloc[-1], 1.0)
        self.assertEqual((fit["2022"]["n"], fit["2022"]["days"]), (23, 20))
        m.loc[23:, "delta"] = -1000
        pd.testing.assert_series_equal(s, replay.fit_predict(x, m)[0])

    def test_sparse_history_and_cutoffs(self):
        x = pd.DataFrame(dict(z=[1, 2]))
        m = pd.DataFrame(
            dict(date=["2021-02-01", "2022-02-01"], scenario="normal", delta=5.0, width=4.0)
        )
        self.assertEqual(replay.fit_predict(x, m)[0].tolist(), [0, 0])
        self.assertEqual(
            replay.close_count(np.array([-1, 0, 0.01, 1.25, 1.26])).tolist(), [0, 0, 1, 1, 2]
        )
