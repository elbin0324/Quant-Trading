import unittest
from importlib.util import find_spec

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m4_exits import PLAN_NAMES, Attempt, label, plans


def reaction(side=1, **changes):
    lo, hi = sorted((5000 - 2 * side, 5000 - side))
    return (
        dict(
            i=0,
            s=57600,
            family="reject",
            mark=5000.0,
            side=side,
            lo=lo,
            hi=hi,
            swing=5000 - 2.5 * side,
            next_level=None,
            atr=2.0,
        )
        | changes
    )


@unittest.skipUnless(RESEARCH, "research extra")
class Geometry(unittest.TestCase):
    def test_mirrored_reactions(self):
        for family in ("reject", "break", "retest"):
            for d in (-1, 1):
                event = reaction(d, family=family)
                if family == "break":
                    event["swing"] = None
                choices = plans(event)
                self.assertEqual(tuple(choices), PLAN_NAMES)
                scalp, structure, clock, runner = choices.values()
                self.assertEqual([c["horizon"] for c in choices.values()], [300, 1560, 3720, 3720])
                self.assertEqual(
                    [c["risk"] for c in choices.values()], [13.72, 26.22, 38.72, 38.72]
                )
                self.assertEqual((scalp["stop"], scalp["target"]), (5000 - 2 * d, 5000 + 3.5 * d))
                self.assertEqual(
                    (structure["stop"], structure["target"]), (5000 - 4.5 * d, 5000 + 9 * d)
                )
                self.assertEqual(clock["stop"], 5000 - 7 * d)
                self.assertEqual(runner["stop"], clock["stop"])
                self.assertIsNone(clock["target"])
                self.assertIsNone(runner["target"])
                self.assertEqual((runner["arm_pts"], runner["trail_pts"]), (10.5, 7))

    def test_obstacle_and_cost_floor(self):
        for d in (-1, 1):

            def choices(room):
                return plans(reaction(d, next_level=5000 + room * d))

            original = choices(20)
            capped = choices(6.25)["structure"]
            self.assertEqual(capped["target"], 5000 + 6 * d)
            self.assertEqual(capped["horizon"], 1200)
            self.assertIsNone(choices(6)["structure"])
            self.assertEqual(choices(3.75)["scalp"], original["scalp"])
            self.assertEqual(choices(3.5), original | dict(scalp=None, structure=None))
            # An obstacle may clear the net-profit floor but still leave < 1.25R.
            self.assertIsNone(plans(reaction(d, atr=4, next_level=5000 + 11.25 * d))["structure"])

    def test_wick_grid_and_exposure_caps(self):
        low_vol = plans(reaction(atr=0.25))
        self.assertEqual([c["horizon"] for c in low_vol.values()], [600, 2700, 7200, 7200])
        wick = plans(reaction(atr=1.9, swing=4994))
        self.assertEqual(wick["structure"]["stop"], 4993.25)
        self.assertEqual(wick["clock"]["stop"], 4993)
        self.assertEqual(wick["scalp"]["stop"], 4998)
        cap = plans(reaction(swing=4981))
        self.assertIsNone(cap["structure"])
        self.assertEqual(cap["clock"]["risk"], 103.72)
        self.assertIsNone(plans(reaction(swing=4980.75))["runner"])
        self.assertFalse(any(plans(reaction(atr=11)).values()))

    def test_only_confirmed_reactions_during_open_segments(self):
        for invalid in (
            {"family": "magnet"},
            {"family": "anticipate"},
            {"side": 0},
            {"atr": 0},
            {"atr": float("nan")},
            {"mark": 5000.1},
            {"lo": 5001},
        ):
            with self.assertRaises(ValueError):
                plans(reaction() | invalid)
        self.assertFalse(any(plans(reaction(mark=4999)).values()))
        for s in (0, 80010, 81000, 82710):
            self.assertTrue(all(plans(reaction(s=s)).values()))
        for s in (80011, 80100, 80999, 82711, 82800):
            self.assertFalse(any(plans(reaction(s=s)).values()))


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def replay(self, event, seconds, moves, delay=6, cost=3.72):
        t = event["s"] + np.asarray(seconds)
        p = event["mark"] + event["side"] * np.asarray(moves)
        results = label(event, t, p, delay, cost=cost)
        for name, plan in plans(event).items():
            if plan is None:
                self.assertIsNone(results[name])
                continue
            order = Attempt(event | plan, delay, cost=cost)
            for j in range(event["i"] + 1, len(t)):
                out = order.advance(int(t[j]), float(p[j]))
                if out is not None:
                    break
            else:
                out = order.finish()
            self.assertEqual(results[name], plan | out)
        return results

    def test_worked_example_and_mirror(self):
        # docs/m4-exits.md. A target touch alone does not fill the resting order.
        moves = [0, 0.25, 0.5, 3.5, 4, 9, 10, 11, 12, 8, 5, 4.25, -7, -7.75]
        for d in (-1, 1):
            out = self.replay(reaction(d), range(0, 42, 3), moves)
            self.assertEqual([a["net"] for a in out.values()], [11.28, 38.78, -44.97, 15.03])
            scalp, structure, clock, runner = out.values()
            self.assertEqual((scalp["hold_s"], scalp["mfe_pts"]), (6, 3))
            self.assertEqual((structure["hold_s"], structure["mfe_pts"]), (12, 8.5))
            self.assertEqual((clock["mae_pts"], clock["mfe_pts"]), (8.25, 11.5))
            self.assertEqual(
                (runner["stop_trigger_s"], runner["stop_at_exit"]), (57630, 5000 + 5 * d)
            )
            self.assertEqual((runner["exit"], runner["hold_s"]), (5000 + 4.25 * d, 27))
            self.assertEqual((runner["mfe_pts"], runner["mae_pts"]), (11.5, 0))
            prefix = self.replay(reaction(d), range(0, 36, 3), moves[:12])
            self.assertEqual(prefix["runner"], runner)
            self.assertEqual(prefix["clock"]["reason"], "unresolved")

    def test_trigger_freezes_stop_and_cancels_target(self):
        t = [0, 6, 12, 15, 18, 21, 24]
        a = self.replay(reaction(), t, [0, 0, 0, -2, 7, -3, 6], delay=12)["scalp"]
        self.assertEqual((a["stop_trigger_s"], a["exit_s"], a["net"]), (57615, 57621, -18.72))
        b = self.replay(reaction(), t, [0, 0, 0, 11, 4, 20, 1], delay=12)["runner"]
        self.assertEqual((b["stop_trigger_s"], b["exit_s"]), (57618, 57624))
        self.assertEqual((b["stop_at_exit"], b["mfe_pts"]), (5004, 20))

    def test_market_entry_through_stop_or_target_and_cost_stress(self):
        out = self.replay(reaction(), [0, 6, 9], [0, -3, -4])["scalp"]
        self.assertEqual((out["stop_trigger_s"], out["hold_s"]), (57606, 3))
        for cost in (3.72, 6.22):
            a = self.replay(reaction(), [0, 6, 9], [0, 5, 6], cost=cost)["scalp"]
            self.assertEqual((a["reason"], a["exit"], a["hold_s"]), ("target", 5003.5, 3))
            self.assertEqual((a["mfe_pts"], a["mae_pts"]), (0, 1.5))
            self.assertEqual((a["risk"], a["net"]), (13.72, round(-7.5 - cost, 2)))

    def test_gap_policy_and_no_fill_across_break(self):
        for seconds, moves in (([0, 11], [0, 1]), ([0, 3, 6], [0, -26, 0])):
            out = self.replay(reaction(), seconds, moves)["clock"]
            self.assertEqual((out["reason"], out["cost"], out["net"]), ("cancel", 0, 0))
        gap = self.replay(reaction(), [0, 6, 17], [0, 1, 20])
        self.assertEqual((gap["scalp"]["reason"], gap["scalp"]["exit"]), ("gap", 5003.5))
        self.assertEqual((gap["clock"]["reason"], gap["clock"]["exit"]), ("gap", 5020))
        for end in (80100, 82800):
            open_fill = self.replay(reaction(s=end - 100), [0, 6, 100, 1000], [0, 0, 12, 5])[
                "clock"
            ]
            self.assertEqual((open_fill["reason"], open_fill["exit_s"]), ("unresolved", end))
            self.assertNotIn("net", open_fill)
            canceled = self.replay(reaction(s=end - 100), [0, 1000], [0, 5])["clock"]
            self.assertEqual((canceled["reason"], canceled["exit_s"]), ("cancel", end))

    def test_frozen_price_requires_changed_mark_even_after_deadline(self):
        t = np.arange(0, 3800, 3)
        flat = np.zeros(len(t))
        out = self.replay(reaction(), t, flat)["scalp"]
        self.assertEqual(out["reason"], "unresolved")
        flat[-1] = -1
        out = self.replay(reaction(), t, flat)["scalp"]
        self.assertEqual((out["reason"], out["hold_s"]), ("gap", t[-1] - 6))

    def test_prearranged_deadline_beats_pending_stop(self):
        for end in (80100, 82800):
            t = np.arange(0, 73, 2)
            path = np.zeros(len(t))
            path[-3:] = [-2, -3, -4]
            out = self.replay(reaction(s=end - 90), t, path)["scalp"]
            self.assertEqual((out["stop_trigger_s"], out["exit_s"]), (end - 22, end - 20))
            self.assertEqual((out["reason"], out["exit"]), ("time", 4997))
            path[-3:] = [3.5, 4, 5]
            out = self.replay(reaction(s=end - 90), t, path)["scalp"]
            self.assertEqual((out["reason"], out["exit"]), ("target", 5003.5))

    def test_irregular_observations_match_incremental_replay(self):
        rng = np.random.default_rng(44)
        for n in range(80):
            event = reaction(
                1 if n % 2 else -1, i=2, atr=rng.uniform(0.3, 6), s=79800 if n % 3 else 1200
            )
            t = np.cumsum(rng.integers(1, 7, 400))
            p = np.cumsum(rng.integers(-3, 4, len(t))) / 4
            if n % 5 == 0:
                t[rng.integers(4, 150) :] += 15
            if n % 7 == 0:
                p[20:90] = p[19]
            self.replay(event, t - t[2], p - p[2], delay=6 if n % 4 < 2 else 12)

    def test_reject_misalignment_and_invalid_cost(self):
        t, p = np.array([0, 6]), np.array([5000, 5001])
        for event in (reaction(), reaction(s=0, i=2), reaction(s=0, mark=5001)):
            with self.assertRaises(ValueError):
                label(event, t, p)
        for kwargs in ({"delay": 0}, {"cost": -1}, {"cost": float("nan")}):
            with self.assertRaises(ValueError):
                label(reaction(s=0), t, p, **kwargs)
