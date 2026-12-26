"""Synthetic portfolio and one-second replay checks without market data."""

import unittest
from collections import Counter
from importlib.util import find_spec

from quant.m3_engine import Engine

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    from quant.m3_evaluate import apply_day, paired


def fill(s, net=6.28):
    return dict(
        entry_s=s + 6,
        entry=5000,
        exit_s=s + 20,
        exit=5000 + (net + 3.72) / 5,
        reason="time",
        gross=round(net + 3.72, 2),
        cost=3.72,
        net=net,
    )


def event(s, *outcomes):
    plans = [
        dict(plan=name, normal=out)
        for name, out in zip(("quick", "structure"), outcomes or [fill(s)])
    ]
    return dict(
        s=s,
        mark=5000,
        side=1,
        family="break",
        price=4999,
        level="prior_day_high",
        x=dict(failed_break=0),
        plans=plans,
    )


def score(rank=0.1, risk=10, threshold=-0.2):
    return dict(
        rank=rank,
        threshold=threshold,
        net=rank * risk,
        ranked=rank >= threshold,
        eligible=rank >= threshold and rank > 0,
    )


def replay(events, scores=None, policy="full"):
    if scores is None:
        scores = [score() for e in events for _ in e["plans"]]
    return [row for row, _, _ in apply_day("2024-01-02", events, scores, policy)]


@unittest.skipUnless(RESEARCH, "requires research extra")
class PortfolioTests(unittest.TestCase):
    def test_simultaneous_plans_use_rank_before_dollar_forecast_or_realized_payoff(self):
        for quick, structure in ((6.28, -8.72), (-8.72, 6.28)):
            ev = event(100, fill(100, quick), fill(100, structure))
            # Structure ranks higher despite the smaller dollar forecast.
            (row,) = replay([ev], [score(0.1, 30), score(0.2, 10)])
            self.assertEqual((row["plan"], row["net"]), ("structure", structure))
            self.assertEqual((row["rank"], row["forecast"], row["threshold"]), (0.2, 2, -0.2))
            self.assertEqual(row["alternate"], dict(fill(100, quick), plan="quick"))
            (tie,) = replay([ev], [score(), score()])
            self.assertEqual((tie["plan"], tie["net"]), ("quick", quick))

    def test_positive_forecast_gate_is_additional_to_activity_cutoff(self):
        events = [event(s) for s in (100, 500, 900, 1300)]
        scores = [score(-0.3), score(-0.2), score(0), score(0.1)]
        self.assertEqual([r["s"] for r in replay(events, scores)], [1300])
        active = replay(events, scores, "activity")
        self.assertEqual([r["forecast"] for r in active], [-2, 0, 1])

    def test_earliest_fill_blocks_better_later_scores_through_exit_plus_299(self):
        events = [event(100), event(110, fill(110), fill(110)), event(419), event(420)]
        scores = [score(v) for v in (0.1, 0.8, 0.9, -1, 0.2)]
        rows = replay(events, scores)
        self.assertEqual([(r["s"], r["forecast"]) for r in rows], [(100, 1), (420, 2)])

    def test_daily_fills_and_loss_caps(self):
        events = [event(s) for s in (100, 500, 900, 1300)]
        self.assertEqual([r["s"] for r in replay(events)], [100, 500, 900])
        for loss, count in ((-50, 2), (-49.99, 3)):
            losses = [event(s, fill(s, loss)) for s in (100, 500, 900)]
            self.assertEqual(len(replay(losses)), count)

    def test_cancels_release_next_second_and_count_toward_five_attempts(self):
        events = [
            event(s, dict(reason="cancel", exit_s=s + 11, gross=0, cost=0, net=0))
            for s in (100, 111, 112, 124, 136)
        ]
        rows = replay(events + [event(148), event(500)], policy="extra")
        self.assertEqual([r["s"] for r in rows], [100, 112, 124, 136, 148])
        self.assertEqual([r["cost"] for r in rows[:-1]], [0] * 4)
        self.assertAlmostEqual(rows[-1]["cost"], 6.22)

    def test_gap_and_unresolved_both_lock_session_only_gap_has_pnl(self):
        gap = dict(fill(100), reason="gap")
        unresolved = dict(entry_s=106, entry=5000, exit_s=120, reason="unresolved")
        for out in (gap, unresolved):
            (row,) = replay([event(100, out), event(600)], policy="extra")
            self.assertEqual(row["reason"], out["reason"])
            if out is gap:
                self.assertEqual(row["net"], 3.78)
            else:
                self.assertTrue({"exit", "cost", "net"}.isdisjoint(row))

    def test_delay_and_extra_cost_change_limits_without_mutating_normal_results(self):
        events = [event(s, fill(s, -48.72)) for s in (100, 420, 800)]
        for e in events:
            e["plans"][0]["slow"] = fill(e["s"] + 6)
        delayed = replay(events, policy="delay")
        self.assertEqual([r["entry_s"] for r in delayed], [112, 812])
        extra = replay(events, policy="extra")
        self.assertEqual([r["net"] for r in extra], [-51.22, -51.22])
        for row in extra:
            self.assertAlmostEqual(row["cost"], 6.22)
        normal = replay(events)
        self.assertEqual([(r["cost"], r["net"]) for r in normal], [(3.72, -48.72)] * 3)

    def test_paired_requires_two_exits_and_accumulates_absolute_entry_difference(self):
        stats = Counter()
        es = fill(100)
        partial = dict(reason="unresolved", entry=5000, entry_s=106)
        paired(stats, dict(normal=es))
        paired(stats, dict(normal=es, mes=partial))
        paired(stats, dict(normal=partial, mes=es))
        self.assertFalse(stats)
        paired(stats, dict(normal=es, mes=dict(es, entry=4999.75)))
        mes = dict(fill(101, -8.72), entry=5000.5, reason="stop")
        paired(stats, dict(normal=es, mes=mes))
        self.assertEqual((stats["fills"], stats["abs_entry_pts"]), (2, 0.75))
        self.assertEqual((stats["same_entry_second"], stats["same_exit_reason"]), (1, 1))
        self.assertAlmostEqual(stats["es_net"], 12.56)
        self.assertAlmostEqual(stats["mes_net"], -2.44)


class SecondClockTests(unittest.TestCase):
    def test_end_stamped_samples_stay_in_the_minute_they_measure(self):
        engine = Engine(seconds=True)
        for s in range(1, 61):
            engine.tick(s, (5000 if s < 60 else 5001, 16000, 2200, 17, 10))
        self.assertEqual(engine.bars, [])
        engine.tick(61, (5002, 16000, 2200, 17, 7))
        (bar,) = engine.bars
        self.assertEqual((bar.m, bar.c, bar.volume, bar.source), (0, 5001, 600, "second"))
        self.assertEqual(bar.samples[-1], (60, 5001, 600))
        self.assertEqual(engine.bar.samples, [(61, 5002, 7)])

    def test_signal_time_is_observation_time_but_pace_uses_elapsed_bar_seconds(self):
        engine = Engine(daily=(("prior_day_high", 5014, 5),), seconds=True)
        touch = 17 * 60 + 15
        for s in range(1, 1201):
            offset = (0, 0.5, -0.5, 0)[(s - 1) % 60 // 15]
            price = 5014 if s == touch else 5010 + offset
            self.assertIsNone(engine.tick(s, (price, 16000, 2200, 17, 10)))
        first = engine.tick(1201, (5011.5, 16000, 2200, 17, 10))
        self.assertEqual((first["s"], first["x"]["mem_age"]), (1201, 1201 - touch))
        (visit,) = first["detail"]["recent"]
        self.assertEqual((visit["s"], visit["pace"]), (touch, 1))
        for s in range(1202, 1260):
            engine.tick(s, (5011.5, 16000, 2200, 17, 10))
        last = engine.tick(1260, (5013.25, 16000, 2200, 17, 10))
        self.assertEqual((last["s"], last["x"]["minute"], last["x"]["vol_pace"]), (1260, 20, 1))
