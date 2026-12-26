"""Synthetic first-passage, execution and independent streaming checks for Model 7."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m7_exit import distance, eligible, replay

PAUSE, CONTINUOUS = "2021-06-25", "2021-06-28"
SEGMENTS = ((PAUSE, 80100), (CONTINUOUS, 82800))
S, REF = 57600, 5000.0


def sample(times, moves, *, i=0, day=CONTINUOUS, s=S, pts=6.0, delay=6):
    return replay(day, s + np.asarray(times), REF + np.asarray(moves), i, pts, delay)


def stream(day, t, p, i, pts, delay):
    """Independent observation-by-observation replay on ordinary Python lists."""
    limit = 80100 if day == PAUSE else 82800
    last, mark = t[i], p[i]
    moved, barrier = last, None
    for j in range(i - 1, -1, -1):
        if moved - t[j] > 10 or p[j] != mark:
            break
        moved = t[j]

    row = dict(
        entry_s=None,
        entry=None,
        exit_s=limit,
        exit=None,
        barrier_s=None,
        reason="cancel",
        gross=0.0,
    )
    for now, price in zip(t[i + 1 :], p[i + 1 :]):
        if now >= limit:
            break
        if now - moved >= 180 and price == mark:
            continue
        if now - moved >= 180 or now - last > 10 or abs(price - mark) > mark * 0.005:
            if row["entry"] is None:
                row["exit_s"] = now
                break
            reason = "gap"
        else:
            if price != mark:
                moved = now
            last, mark = now, price
            if row["entry"] is None:
                if now >= t[i] + delay:
                    row.update(entry_s=now, entry=price, reason="unresolved", gross=None)
                    due = min(now + 5400, limit - 30)
                continue
            if row["barrier_s"] is not None and row["barrier_s"] + delay // 2 <= min(now, due):
                reason = barrier
            elif now >= due:
                reason = "time"
            else:
                if row["barrier_s"] is None and abs(price - row["entry"]) >= pts:
                    row["barrier_s"] = now
                    barrier = "upper" if price > row["entry"] else "lower"
                continue
        row.update(exit_s=now, exit=price, reason=reason, gross=5 * (price - row["entry"]))
        break
    return row


@unittest.skipUnless(RESEARCH, "research extra")
class Geometry(unittest.TestCase):
    def test_tick_rounding_floor_and_cap(self):
        for atr, points in ((0.01, 6), (1, 6), (1.00001, 6.25), (1.625, 9.75), (3.31, 20), (9, 20)):
            self.assertEqual(distance(atr), points)
        for bad in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                distance(bad)

    def test_eligibility_at_open_pause_and_close(self):
        for day, limit in SEGMENTS:
            self.assertTrue(eligible(day, 0))
            self.assertTrue(eligible(day, limit - 1845))
            for s in (-1, limit - 1844, limit, 81000, 82799, 82800):
                self.assertFalse(eligible(day, s))
        self.assertTrue(eligible(CONTINUOUS, 80100))
        self.assertFalse(eligible(PAUSE, 80500))

    def test_invalid_decision(self):
        for bad in (None, 0, 5.75, 6.1, 20.25, float("nan")):
            with self.assertRaises(ValueError):
                sample([0], [0], pts=bad)
        for kw in (dict(i=-1), dict(i=1), dict(delay=3), dict(s=80956), dict(s=0.5)):
            with self.assertRaises(ValueError):
                sample([0], [0], **kw)
        for p in ([], [0.1], [-REF], [float("nan")]):
            with self.assertRaises(ValueError):
                sample([0], p)


@unittest.skipUnless(RESEARCH, "research extra")
class Execution(unittest.TestCase):
    def test_mirror_first_hit_irrevocable_and_uncapped(self):
        # Worked example in docs/m7-exits.md. Trigger at index 1, after contact.
        times = [-6, 0, 5, 8, 10, 12, 13, 15, 18, 21]
        for sign, first, second in ((1, "upper", "lower"), (-1, "lower", "upper")):
            moves = sign * np.array([-1, 0, 8, 1, 6.75, 7, -5.25, 9, 0, 9])
            r = sample(times, moves, i=1)
            self.assertEqual((r["entry_s"], r["entry"]), (S + 8, REF + sign))
            self.assertEqual((r["reason"], r["barrier_s"]), (first, S + 12))
            self.assertEqual(
                (r["exit_s"], r["exit"], r["gross"]), (S + 15, REF + 9 * sign, 40 * sign)
            )
            self.assertEqual(r, sample(times[:8], moves[:8], i=1))
            slow = sample(times, moves, i=1, delay=12)
            self.assertEqual((slow["entry_s"], slow["entry"]), (S + 12, REF + 7 * sign))
            self.assertEqual((slow["reason"], slow["barrier_s"]), (second, S + 13))
            self.assertEqual((slow["exit_s"], slow["gross"]), (S + 21, 10 * sign))

    def test_no_trailing_and_irregular_ninety_minute_timeout(self):
        # Latest continuous stressed entry. First mark after its deadline is six seconds late.
        times = np.r_[0, 5, 11, np.arange(21, 5421, 10), 5419, 5427]
        moves = np.arange(len(times)) % 2 * 0.25
        moves[3:6] = [0, 5.75, -5.75]
        moves[-1] = -2
        r = sample(times, moves, delay=12)
        self.assertEqual((r["entry_s"], r["barrier_s"]), (S + 21, None))
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("time", S + 5427, -10))

    def test_deadline_priority_and_segment_buffer(self):
        for day, limit in SEGMENTS:
            for delay in (6, 12):
                for s, due in ((S, delay + 5400), (limit - 1845, 1815)):
                    times = np.arange(due + 10)
                    for hit, reason in (
                        (due - delay // 2, "lower"),
                        (due - 1, "time"),
                        (due, "time"),
                    ):
                        moves = times % 2 * 0.25
                        moves[hit:] = -6
                        r = sample(times, moves, day=day, s=s, delay=delay)
                        self.assertEqual(
                            (r["reason"], r["exit_s"], r["gross"]), (reason, s + due, -30)
                        )
                        self.assertEqual(r["barrier_s"], s + hit if hit < due else None)

    def test_gap_cancels_or_exits_even_while_order_pending(self):
        for times, moves in (([0, 11], [0, 1]), ([0, 6], [0, 25.25])):
            r = sample(times, moves)
            self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", S + times[1], 0))
            for key in ("entry_s", "entry", "exit", "barrier_s"):
                self.assertIsNone(r[key])
        # Exactly ten seconds and 0.5% are continuous.
        r = sample([0, 10, 21], [0, 25, 24])
        self.assertEqual((r["entry"], r["reason"], r["gross"]), (5025, "gap", -5))
        for at, price in ((20, -1), (12, -27)):
            r = sample([0, 6, 9, at], [0, 0, 6, price])
            self.assertEqual((r["reason"], r["barrier_s"]), ("gap", S + 9))
            self.assertEqual((r["exit_s"], r["gross"]), (S + at, 5 * price))

    def test_flat_before_trigger_and_stale_return_after_deadline(self):
        times = np.arange(-174, 10, 3)
        moves = np.zeros(len(times))
        moves[-1] = 1
        r = sample(times, moves, i=58)
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", S + 9, 0))
        times = np.arange(-27, 5434, 3)
        moves = np.zeros(len(times))
        r = sample(times, moves, i=9)
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("unresolved", 82800, None))
        moves[-1] = 0.25
        r = sample(times, moves, i=9)
        self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("gap", S + 5433, 1.25))
        moves[times == 153] = 1
        self.assertEqual(sample(times, moves, i=9)["exit_s"], S + 153)
        # A pre-trigger gap resets the unchanged-price clock.
        self.assertEqual(sample([-200, 0, 6, 9], [0, 0, 0, 1], i=1)["entry_s"], S + 6)

    def test_no_fills_in_the_pause_or_a_later_segment(self):
        for day, limit in SEGMENTS:
            for later in ([], [1845, 2745]):
                s = limit - 1845
                r = sample([0, *later], [0] + [1] * len(later), s=s, day=day)
                self.assertEqual((r["reason"], r["exit_s"], r["gross"]), ("cancel", limit, 0))
                r = sample([0, 6, 9, *later], [0, 1, 7] + [8] * len(later), s=s, day=day)
                self.assertEqual(
                    (r["reason"], r["exit_s"], r["gross"]), ("unresolved", limit, None)
                )
                self.assertEqual((r["entry"], r["barrier_s"], r["exit"]), (5001, s + 9, None))

    def test_irregular_paths_match_streaming_reference(self):
        rng = np.random.default_rng(701)
        reasons = set()
        for n in range(160):
            day, limit = SEGMENTS[n % 2]
            i = 7
            s = S if n % 4 < 2 else limit - 1845
            t = np.cumsum(rng.integers(1, 11, size=1200))
            t += s - t[i]
            q = rng.integers(-3, 4, size=len(t)) * 0.25
            p = REF + (q if n % 5 == 0 else np.cumsum(q))
            pts = int(rng.integers(24, 81)) * 0.25
            if n % 7 == 0:
                t[rng.integers(i + 1, 100) :] += 11
            if n % 11 == 0:
                p[rng.integers(i + 1, 100) :] += 45
            if n % 13 == 0:
                p[10:110] = p[9]
            if n % 17 == 0:
                t = t[: i + 1 + n % 12]
                p = p[: len(t)]
            t.flags.writeable = p.flags.writeable = False
            for delay in (6, 12):
                actual = replay(day, t, p, i, pts, delay)
                expected = stream(day, t.tolist(), p.tolist(), i, pts, delay)
                self.assertEqual(actual, expected, (n, delay))
                reasons.add(actual["reason"])
        self.assertEqual(reasons, {"upper", "lower", "time", "cancel", "gap", "unresolved"})


if __name__ == "__main__":
    unittest.main()
