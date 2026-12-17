import unittest
from importlib.util import find_spec

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    from quant import m2_sim
    from quant.m3_analysis import exits
    from quant.m3_exits import Attempt, path, plans


def action(side=1, s=0, horizon=120):
    return dict(
        side=side,
        s=s,
        mark=5000.0,
        stop=5000 - 2 * side,
        target=5000 + 4 * side,
        horizon=horizon,
    )


@unittest.skipUnless(RESEARCH, "research extra")
class Plans(unittest.TestCase):
    def test_signed_zone_and_wick(self):
        for family in ("anticipate", "reject", "break", "retest"):
            for side in (-1, 1):
                low, high = sorted((5000 - 2 * side, 5000 - side))
                q, z = plans(family, side, 5000, low, high, swing=5000 - side * 2.5, scale=2)
                self.assertEqual((q["plan"], z["plan"]), ("quick", "structure"))
                self.assertEqual((q["stop"], z["stop"]), (5000 - side * 1.5, 5000 - side * 3))
                self.assertEqual((q["target"], z["target"]), (5000 + side * 2, 5000 + side * 6))
                self.assertEqual((q["risk"], z["risk"]), (7.50, 15.00))
                self.assertEqual((q["horizon"], z["horizon"]), (120, 660))

    def test_magnet_and_intervening_obstacle(self):
        for side in (-1, 1):
            low, high = sorted((5000 + 8 * side, 5000 + side * 9))
            args = ("magnet", side, 5000, low, high)
            q, z = plans(*args, scale=2)
            self.assertEqual((q["risk_pts"], z["risk_pts"]), (2.0, 3.0))
            self.assertEqual((q["reward_pts"], z["reward_pts"]), (2.5, 7.75))
            self.assertEqual(z["target"], 5000 + 7.75 * side)
            _, closer = plans(*args, scale=2, next_level=5000 + 5.0 * side)
            self.assertEqual(closer["target"], 5000 + 4.75 * side)
            self.assertEqual(plans(*args, scale=2, next_level=5000 + 1.5 * side), [])

    def test_room_and_exposure_are_independent_per_plan(self):
        args = ("reject", 1, 5000, 4998, 4999)
        q, z = plans(*args, scale=2, swing=4988.5, next_level=5001.75)
        self.assertEqual(z["risk"], 60)
        self.assertEqual((q["reward_pts"], z["reward_pts"]), (1.5, 1.5))
        self.assertEqual(plans(*args, scale=2, swing=4988.25, next_level=5001.75), [q])
        self.assertEqual(plans(*args, scale=2, next_level=5001.5), [])
        self.assertEqual(plans("magnet", 1, 5000, 4998, 4999), [])

    def test_overnight_floor_and_tick_rounding(self):
        q, z = plans("magnet", 1, 5000, 5002, 5003, scale=0.5)
        self.assertEqual((q["risk_pts"], z["risk_pts"]), (1.5, 1.5))
        self.assertEqual((q["horizon"], z["horizon"]), (300, 1200))
        q, z = plans("break", 1, 5000, 4998.5, 4999, scale=3.1)
        self.assertEqual((q["risk_pts"], z["risk_pts"]), (2.5, 3.25))
        self.assertEqual((q["reward_pts"], z["reward_pts"]), (3, 6.5))

    def test_invalid_geometry(self):
        for args in [
            ("unknown", 1, 5000, 4998, 4999),
            ("break", 0, 5000, 4998, 4999),
            ("break", 1, 5000, 4999, 4998),
            ("reject", 1, 5000.1, 4998, 4999),
            ("reject", 1, 5000, 4998, float("nan")),
        ]:
            with self.assertRaises(ValueError):
                plans(*args)


@unittest.skipUnless(RESEARCH, "research extra")
class Paths(unittest.TestCase):
    def check_replay(self, row, seconds, prices, delay=6):
        """Cross-check incremental replay and the original accounting rules."""
        result = path(row, seconds, prices, 0, delay)
        original = m2_sim.path(row, seconds, prices, 0, delay)
        self.assertEqual(original, {k: result[k] for k in original})
        order = Attempt(row, delay)
        for s, p in zip(seconds[1:], prices[1:]):
            live = order.advance(s, p)
            if live is not None:
                break
        else:
            live = order.finish()
        self.assertEqual(live, {k: v for k, v in result.items() if not k.startswith("post")})
        return result

    def test_delayed_fill_excursions_and_target_penetration(self):
        for side in (1, -1):
            out = self.check_replay(
                action(side),
                [0, 3, 7, 9, 12, 15, 18],
                [5000 + side * d for d in [0, 5, 1, -1, 4, 3, 8]],
            )
            self.assertEqual((out["reason"], out["net"]), ("target", 11.28))
            self.assertEqual((out["entry_s"], out["entry_slip_pts"], out["hold_s"]), (7, 1, 11))
            # Target touched at 12 and confirmed at 18. No improvement on the limit.
            self.assertEqual((out["mfe_pts"], out["mfe_s"]), (3, 5))
            self.assertEqual((out["mae_pts"], out["mae_s"]), (2, 2))
            self.assertEqual(out["giveback_pts"], 0)
            self.assertIsNone(out["stop_trigger_s"])

    def test_worked_example_same_entry_different_exits(self):
        # docs/m3-exits.md. 10:00 Eastern is 16 hours into the session.
        t = list(range(57600, 57640, 3))
        p = [
            5000,
            5000.25,
            5000.5,
            5000.25,
            5001.25,
            5002,
            5003,
            5001.75,
            5001,
            5000,
            4999.5,
            4998,
            4997,
            4996.5,
        ]
        actions = plans("reject", 1, 5000, 4998, 4999, swing=4997.5, scale=2)
        row = dict(s=t[0], mark=p[0], side=1)
        q, z = (self.check_replay(row | bracket, t, p) for bracket in actions)
        self.assertEqual((q["entry"], z["entry"]), (5000.5, 5000.5))
        self.assertEqual((q["exit"], q["hold_s"], q["net"]), (5002, 12, 3.78))
        self.assertEqual((q["mfe_pts"], q["mae_pts"], q["giveback_pts"]), (1.5, 0.25, 0))
        self.assertEqual((z["exit"], z["hold_s"], z["net"]), (4996.5, 33, -23.72))
        self.assertEqual((z["mfe_pts"], z["mae_pts"], z["giveback_pts"]), (2.5, 4, 6.5))
        self.assertEqual((z["mfe_s"], z["stop_trigger_s"]), (12, 57636))

    def test_stop_delay_and_loss_beyond_planned_risk(self):
        for delay in (6, 12):
            out = self.check_replay(
                action(),
                [0, 5, delay, delay + 3, delay + 6, delay + 8, delay + 10, delay + 12],
                [5000, 4999, 5000, 5001, 4998, 4997.5, 4997, 4996],
                delay,
            )
            self.assertEqual((out["reason"], out["stop_trigger_s"]), ("stop", delay + 6))
            self.assertEqual(out["hold_s"], 10 if delay == 6 else 12)
            loss = 3 if delay == 6 else 4
            self.assertEqual((out["mfe_pts"], out["mae_pts"]), (1, loss))
            self.assertEqual(out["giveback_pts"], 1 + loss)
            self.assertEqual(out["net"], -5 * loss - 3.72)

    def test_entry_through_stop_and_no_simultaneous_target(self):
        out = self.check_replay(action(), [0, 6, 9], [5000, 4997, 4996])
        self.assertEqual((out["stop_trigger_s"], out["hold_s"], out["reason"]), (6, 3, "stop"))
        out = self.check_replay(action(), [0, 6, 9], [5000, 5006, 5005])
        self.assertEqual((out["exit_s"], out["exit"], out["gross"]), (9, 5004, -10))

    def test_time_exit_beats_pending_stop_and_freezes_plan(self):
        row = action(horizon=5)
        order = Attempt(row)
        row.update(stop=4900, target=5001, horizon=90)
        self.assertIsNone(order.advance(6, 5000))
        self.assertIsNone(order.advance(9, 5002))
        self.assertIsNone(order.advance(10, 4998))
        out = order.advance(11, 4997)
        self.assertEqual(
            (out["reason"], out["stop_trigger_s"], out["giveback_pts"]), ("time", 10, 5)
        )

    def test_outages_and_pause(self):
        out = self.check_replay(action(), [0, 11], [5000, 5001])
        self.assertEqual((out["reason"], out["net"], out["cost"]), ("cancel", 0, 0))
        out = self.check_replay(action(), [0, 6, 17], [5000, 5001, 4999])
        self.assertEqual((out["reason"], out["mae_pts"]), ("gap", 2))
        out = self.check_replay(action(s=80000), [80000, 80006, 81000], [5000, 5000, 5001])
        self.assertEqual(out["reason"], "unresolved")
        self.assertNotIn("net", out)
        with self.assertRaises(ValueError):
            path(action(), [0, 6, 9], [5000, 5001, 5002], 1)

    def test_post_exit_windows_are_retrospective(self):
        for side in (-1, 1):
            row = action(side)
            t = [0, 6, 9] + list(range(12, 310, 3))
            p = [5000, 5000, 5000 + 6 * side] + [5000 + 4 * side] * 100
            for elapsed, change in ((3, -1), (60, 1), (63, 3), (120, -2), (300, 4)):
                p[t.index(9 + elapsed)] += change * side
            out = self.check_replay(row, t, p)
            self.assertEqual((out["post60_mfe_pts"], out["post60_mae_pts"]), (1, 1))
            self.assertEqual((out["post300_mfe_pts"], out["post300_mae_pts"]), (4, 2))
            prefix = path(row, t[:3], p[:3], 0)
            for k, v in prefix.items():
                if k.startswith("post"):
                    self.assertIsNone(v)
                else:
                    self.assertEqual(out[k], v)

    def test_post_exit_gap_invalidates_only_incomplete_window(self):
        # The first minute ends between two observations. The later mark
        # establishes coverage without contributing its price to this window.
        t = [0, 6, 9] + list(range(16, 80, 7)) + [95]
        p = [5000, 5000, 5005] + [5004.5] * 8 + [5006, 5007, 5006]
        out = self.check_replay(action(), t, p)
        self.assertEqual(out["post60_mfe_pts"], 0.5)
        self.assertIsNone(out["post300_mfe_pts"])
        self.assertIsNone(out["post300_mae_pts"])


@unittest.skipUnless(RESEARCH, "research extra")
class ExitReview(unittest.TestCase):
    @staticmethod
    def trade(side=1, family="reject", which=0, peak=6.25):
        row = dict(date="2020-01-02", family=family, s=0, mark=5000, side=side)
        low, high = sorted((5000 - 2 * side, 5000 - side))
        options = plans(family, side, 5000, low, high, swing=5000 - side * 2.5, scale=2)
        offsets = [0, 0.25, 0.5, 2, 2.25, 2.75, -3, -3.5] + [peak, -7] * 50
        p = [5000 + side * d for d in offsets]
        t = list(range(0, 3 * len(p), 3))
        outcomes = [path(row | plan, t, p, 0) for plan in options]
        return row | options[which] | outcomes[which] | dict(alternate=outcomes[1 - which])

    def test_signed_recovery_needs_extra_tick(self):
        result = exits([self.trade(1, which=1, peak=6), self.trade(-1, which=1)])
        self.assertIn("| Stop | 5 min | 2 / 2 | 9.62 | 3.50 | 2 | 2 |", result)
        self.assertIn("cover the loss in 2 cases", result)
        self.assertIn("one tick through the original target in 1.", result)
        self.assertIn("2 of 2 filled worse than the stop", result)
        self.assertIn("Gross loss exceeded planned risk on 2", result)
        self.assertIn("2 of 2 losing trades", result)

    def test_pairs_include_only_two_completed_exits_at_same_entry(self):
        q, z = self.trade(), self.trade(-1, "retest", 1)
        result = exits(
            [
                q,
                z,
                q | dict(alternate=None),
                z | dict(alternate={"reason": "unresolved"}),
                q | dict(alternate=q["alternate"] | dict(entry_s=7)),
                z | dict(alternate=z["alternate"] | dict(side=1)),
                q | dict(alternate=q["alternate"] | dict(plan="quick")),
            ]
        )
        self.assertIn("| Reject | 1 / 4 | 3.78 | −23.72 | 3.78 | 27.50 |", result)
        self.assertIn("| Retest | 1 / 3 | 3.78 | −23.72 | −23.72 | −27.50 |", result)
        self.assertIn("| All | 2 / 7 | 7.56 | −47.44 | −19.94 | 0.00 |", result)
        self.assertIn("earned more on 1, the same on 0 and less on 1", result)

    def test_target_touch_and_incomplete_future(self):
        rows = []
        for side in (1, -1):
            row = action(side, horizon=9) | dict(plan="quick", risk_pts=2, family="break")
            prices = [5000 + side * d for d in (0, 1, 4, 2, 0)]
            rows.append(row | path(row, [0, 6, 9, 12, 15], prices, 0))
        result = exits(rows)
        self.assertIn("2 reached the target price without a target fill", result)
        self.assertIn("| Time | 1 min | 0 / 2 | — | — | — | — |", result)
        self.assertIn("No entry had two completed plans", result)

    def test_no_trade_or_incomplete_input(self):
        self.assertIn("no completed active trades", exits([]))
        with self.assertRaises(ValueError):
            exits([dict(reason="cancel", plan="structure")])
