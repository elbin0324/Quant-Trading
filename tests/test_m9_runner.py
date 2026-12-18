"""Two-leg intervention clocks, including cases where the target fills at a loss."""

from importlib.util import find_spec
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np

    from quant.m9_exit import replay
    from quant.m9_runner import ACTIONS, alternatives, eligible, trail_points
    from tools.m9_partial import combine, tighten


def example(moves, *, times=None, side=1, delay=6, start=0, atr=1):
    t = start + (np.arange(len(moves)) * 3 if times is None else np.array(times))
    p = 5000 + side * np.asarray(moves, dtype=float)
    row = SimpleNamespace(
        date="2025-01-02",
        s=start,
        trigger=start,
        trigger_mark=5000.0,
        lo=4999.5,
        hi=5000.5,
        atr=atr,
        z_pts=0.25 * np.ceil(max(6, min(20, 6 * atr)) * 4),
        side=side,
    )
    orders = replay(t, p, row, delay)
    return t, p, row, orders["scalp"], orders["runner"], delay, 372 if delay == 6 else 622


@skipUnless(RESEARCH, "research dependencies")
class Intervention(TestCase):
    def test_signs_distinct_clocks_and_second_leg_drawdown(self):
        for side in (-1, 1):
            inputs = example([0, 0, 0, 3, 4, 6, 5, 4, 3, 0.75, -5, -6], side=side)
            t, p, row, a, b, delay, fee = inputs
            paths = alternatives(*inputs)
            self.assertTrue(eligible(a, b))
            self.assertEqual(tuple(paths), ACTIONS)
            self.assertEqual((a["barrier_s"], a["exit_s"], a["gross"]), (9, 12, 20))
            for name, signal, exit_s, gross, low, dd, net in (
                ("hold", 30, 33, -30, -30, 60, -17.44),
                ("lock", 27, 30, -25, -25, 55, -12.44),
                ("close", 12, 15, 30, 0, 0, 42.56),
                ("trail", 21, 24, 15, 0, 15, 27.56),
            ):
                x = paths[name]
                self.assertEqual((x["barrier_s"], x["exit_s"], x["gross"]), (signal, exit_s, gross))
                self.assertEqual((x["low"], x["high"], x["intra_drawdown"]), (low, 30, dd))
                both = combine(t, p, row, a, x, 4, fee)
                self.assertEqual((both["net"], both["cost"], both["risk"]), (net, 7.44, 47.44))
            self.assertEqual(b["gross"], -30)

    def test_earlier_peak_ignored_and_risk_or_atr_controls_giveback(self):
        self.assertEqual(trail_points(7.75, 1), 4)
        self.assertEqual(trail_points(4, 1.4), 2.25)
        self.assertEqual(trail_points(4, 1), 2)
        # A gain of 12 triggered the first exit. Only 4 remained when it
        # filled. The new high-water mark starts there and rises to 8.
        inputs = example([0, 0, 0, 12, 4, 3, 8, 6, 5.75, 7, 0.75, 1], atr=1.4)
        trail = alternatives(*inputs)["trail"]
        self.assertEqual((trail["barrier_s"], trail["exit_s"], trail["gross"]), (24, 27, 35))
        self.assertEqual(trail["high"], 60)

    def test_pending_stop_or_unfilled_target_leaves_all_paths_alone(self):
        for moves, delay in (
            ([0, 0], 6),
            ([0, 0, 0, 3], 6),
            ([0, 0, 0, -4, 6], 6),
            ([0, 0, 0, 3, -4, 6], 6),  # simultaneous stop trigger and target fill
            ([0, 0, 0, 0, 0, 3, -5, 0.5, 2, -1], 12),  # already pending
        ):
            inputs = example(moves, delay=delay)
            first, runner = inputs[3:5]
            self.assertFalse(eligible(first, runner))
            self.assertEqual(alternatives(*inputs), dict.fromkeys(ACTIONS, runner))

    def test_target_can_fill_at_a_loss_and_new_stop_cannot_replace_exit(self):
        # The target touch at 15 arms nothing. Its fill at 21 loses one
        # point. The new order is irrevocable despite the later -5 print.
        for side in (-1, 1):
            inputs = example([0, 0, 0, 0, 0, 3, 4, -1, -5, 2, 4], side=side, delay=12)
            first, runner = inputs[3:5]
            self.assertEqual(first["gross"], -5)
            self.assertTrue(eligible(first, runner))
            self.assertEqual(runner["barrier_s"], 24)
            paths = alternatives(*inputs)
            for key in ("lock", "close", "trail"):
                r = paths[key]
                self.assertEqual(
                    (r["reason"], r["barrier_s"], r["exit_s"], r["gross"]), (key, 21, 27, 10)
                )

    def test_stress_fee_floor_and_irregular_return(self):
        # Six-second readiness at 27. First subsequent mark is second 30.
        inputs = example(
            [0, 0, 0, 3, 1.25, 2, 0.75, 3], times=[0, 6, 12, 15, 21, 25, 30, 34], delay=12
        )
        for key in ("lock", "close", "trail"):
            x = alternatives(*inputs)[key]
            self.assertEqual((x["barrier_s"], x["exit_s"], x["gross"]), (21, 30, 3.75))

    def test_gap_or_missing_data_after_target(self):
        for extra, reason in (([], "unresolved"), ([24], "gap")):
            times = [0, 6, 9, 12, *extra]
            inputs = example([0, 0, 3, 0.75] + [-6] * len(extra), times=times)
            out = alternatives(*inputs)
            self.assertTrue(eligible(*inputs[3:5]))
            for r in out.values():
                self.assertEqual((r["reason"], r["exit_s"]), (reason, 24 if extra else 82800))
            for key in ("close", "trail"):
                self.assertEqual(out[key]["barrier_s"], 12)
            self.assertEqual(out["lock"], out["hold"])

    def test_exact_tie_earlier_deadline_and_simultaneous_fill(self):
        for start, due in ((0, 5406), (82800 - 1845, 1815)):
            for remaining in (3, 2, 0):
                t = np.arange(due + 1)
                move = t % 2 * 0.25
                move[due - remaining - 3] = 3
                inputs = example(move, times=t, start=start)
                out = alternatives(*inputs)
                self.assertEqual(eligible(*inputs[3:5]), remaining > 0)
                for key in ("close", "trail"):
                    x = out[key]
                    self.assertEqual(
                        (x["reason"], x["exit_s"]), (key if remaining == 3 else "time", start + due)
                    )
                    self.assertEqual(x["barrier_s"], start + due - remaining if remaining else None)

    def test_prefix_eligibility_and_legacy_tighten_parity(self):
        rng = np.random.default_rng(9987)
        active = 0
        for n in range(120):
            times = np.cumsum(rng.integers(1, 9, 1300))
            times -= times[0]
            moves = np.cumsum(rng.integers(-4, 5, len(times))) * 0.25
            moves -= moves[0]
            if n % 5 == 0:
                times[70:] += 12
            if n % 7 == 0:
                moves[35:100] = moves[34]
            if n % 11 == 0:
                times, moves = times[:80], moves[:80]
            for delay in (6, 12):
                inputs = example(moves, side=(-1) ** n, delay=delay, times=times)
                t, p, row, a, b, _, fee = inputs
                out = alternatives(*inputs)
                self.assertEqual(
                    combine(t, p, row, a, out["lock"], 4, fee),
                    combine(t, p, row, a, tighten(*inputs), 4, fee),
                )
                j = t.searchsorted(a["exit_s"], side="right")
                before = replay(t[:j], p[:j], row, delay)
                self.assertEqual(eligible(a, b), eligible(before["scalp"], before["runner"]))
                if eligible(a, b):
                    active += 1
                    for key in ("close", "trail"):
                        k = t.searchsorted(out[key]["exit_s"], side="right")
                        prefix = replay(t[:k], p[:k], row, delay)
                        check = alternatives(
                            t[:k], p[:k], row, prefix["scalp"], prefix["runner"], delay, fee
                        )
                        self.assertEqual(check[key], out[key])
        self.assertGreater(active, 50)
