"""Check one-minute review actions and the funded per-contract settlements together."""

import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

HAS_RESEARCH = all(find_spec(n) for n in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_account import replay
    from quant.m21_paths import paths
    from quant.m21_reconcile import verify
    from quant.m24_funding import check
    from quant.m24_paths import KEY, apply, reviews

DAY, S, MARK = "2026-01-15", 60000, 24000
DAYS = [DAY, "2026-01-16"]


def fixture(changes, *, forecast=0.0, variant="learned", side=1, end=1800):
    times = np.arange(0, end + 1, 3)
    offsets = np.array([side * changes.get(t, (t // 3) % 2) for t in times])
    raw = np.column_stack([S + times, (MARK + offsets) / 4])
    e = pd.DataFrame(
        [
            dict(
                date=DAY,
                s=S,
                mark=MARK,
                r=12,
                d=side,
                rule=side,
                kind="pre",
                band=2,
                level_tick=MARK - 2 * side,
                sweep_s=S,
                sweep_mark=MARK,
            )
        ]
    )
    p = paths(DAY, raw, e, horizon=1800)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "traces.json.gz"
        with gzip.open(file, "wt") as f:
            json.dump([DAY, S, times.tolist(), offsets.tolist()], f)
        r = reviews(e, p, file)
    a = r[[*KEY, "eligible"]].copy()
    a["predicted_gain"] = np.where(a.eligible, forecast, np.nan)
    a["flatten"] = a.predicted_gain.le(0).astype(int)
    choices = {"hold": 0, "learned": a.flatten, "flat": a.eligible.astype(int)}
    edited = apply(p, r, a.assign(flatten=choices[variant]))
    scores = e[["date", "s"]].assign(
        full_side=side,
        base_side=0,
        n_long_trail=1,
        n_short_trail=1,
        z_long_trail=1,
        z_short_trail=1,
    )
    ledger, daily, account = replay(DAYS, e, edited, scores, lambda _: raw, deterministic=True)
    verify(DAYS, e, edited, scores, ledger, daily, account, deterministic=True, horizon=1800)
    check(e, p, edited, r, a, ledger, variant=variant)
    return e, p, edited, r, a, ledger


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Funding(unittest.TestCase):
    def test_in_flight_first_sale_and_two_delayed_review_sales(self):
        changes = {57: 13, 60: 14, 63: 4, 66: -8, 69: 2, 72: -4}
        for sign in (-1, 1):
            *_, ledger = fixture(changes, side=sign)
            for z, first, final, fees in ((6, 4, -8, 372), (12, 2, -4, 622)):
                row = ledger[(ledger.policy == "full_split120") & (ledger.scenario == z)].iloc[0]
                self.assertEqual((row.qty, row.early_qty), (3, 1))
                self.assertEqual((row.early_reason, row.reason), ("target", "review"))
                self.assertEqual((row.early_trigger_s, row.trigger_s), (S + 57, S + 60))
                self.assertEqual((row.early_exit_s, row.exit_s), (S + 57 + z, S + 60 + z))
                self.assertEqual(row.net_cents, (first + 2 * final) * 125 - 3 * fees)
                self.assertEqual(row.release_s, S + 60 + z)

    def test_control_and_score_choices(self):
        changes = {60: 2, 63: 15, 66: 4}
        for variant, score, flatten in (
            ("learned", np.nan, False),
            ("learned", 0.01, False),
            ("learned", 0, True),
            ("hold", -5, False),
            ("flat", 5, True),
        ):
            with self.subTest(variant=variant, score=score):
                _, _, _, _, _, ledger = fixture(changes, variant=variant, forecast=score)
                split = ledger[ledger.policy == "full_split240"]
                self.assertTrue(split.reason.eq("review" if flatten else "trail").all())
                self.assertTrue(split.early_reason.eq("review" if flatten else "target").all())
                self.assertTrue(split.touch_s.isna().eq(flatten).all())

    def test_stop_wins_ties_and_missing_review_sale_is_unknown(self):
        _, _, _, r, _, ledger = fixture({60: -12})
        self.assertFalse(r.eligible.any())
        self.assertTrue(ledger.reason.eq("stop").all())
        _, _, _, r, _, ledger = fixture({60: 1}, end=60)
        self.assertTrue(r.eligible.all())
        self.assertTrue(ledger.reason.eq("unresolved").all())
        self.assertTrue(ledger.net_cents.isna().all())

    def test_reject_unauthorized_edits_and_mispriced_legs(self):
        e, p, t, r, a, ledger = fixture({57: 13, 60: 14})
        for i, col, value in (
            (0, "sweep_s", S - 60),
            (2, "early_trigger_s", S + 60),
            (2, "static_exit", MARK + 1),
            (2, "trail_exit", MARK - 10),
            (3, "gain", -99.0),
            (4, "predicted_gain", 0.01),
            (5, "early_qty", 0),
        ):
            args = [e, p, t, r, a, ledger]
            args[i] = args[i].assign(**{col: value})
            with self.subTest(table=i, column=col), self.assertRaises(ValueError):
                check(*args)
        opposite = t.copy()
        opposite.loc[opposite.side == -1, "trail_reason"] = "review"
        with self.assertRaises(ValueError):
            check(e, p, opposite, r, a, ledger)
        with self.assertRaises(ValueError):
            check(e, p, t, r, a, ledger.iloc[:-1])
