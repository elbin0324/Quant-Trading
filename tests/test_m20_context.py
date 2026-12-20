"""Synthetic checks of the historical clock comparison, independent of any price archive."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m20_context as audit


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class InteriorMinutes(unittest.TestCase):
    def setUp(self):
        self.day = "2025-02-04"
        first = dict(version=16, date=self.day, s=59400, d=1, side=1)
        self.keys = first
        self.candidates = pd.DataFrame(
            [
                dict(
                    **first,
                    paired=True,
                    entry_s=59406,
                    first=991,
                    end=993,
                    cut=59590,
                    stop=98.0,
                    target=104.0,
                    reason="target",
                )
            ]
        )
        self.evidence = pd.DataFrame([dict(**first, barrier="stop", minute=991, deep=1)])

    def test_barriers_and_side(self):
        high = np.array([100, 104.25])
        low = np.array([98, 99])
        # The first touch is exact, while only a later bar penetrates a tick.
        self.assertEqual(audit.trace(high, low, 1, 98, 104), ("stop", 0, 1))
        self.assertEqual(audit.trace(high, low, -1, 104, 98), ("target", 0, 1))
        self.assertEqual(audit.trace(high, low, -1, 104, -np.inf), ("stop", 1, 1))
        self.assertEqual(audit.trace(high, low, 1, 97, np.inf), ("none", -1, 0))
        low[1] = 98
        self.assertEqual(audit.trace(high[1:], low[1:], 1, 98, 104), ("both", 0, 1))
        high[1] = np.nan
        self.assertEqual(audit.trace(high, low, 1, 98, 104), ("missing", -1, 0))

    def test_strict_interior_and_deadline(self):
        row = self.keys.copy()
        del row["version"], row["side"]
        v15 = pd.DataFrame([dict(**row, stage=1, n_entry_s=59460, level=100, excursion=4.25)])
        v16 = pd.DataFrame(
            [
                dict(
                    **row,
                    wide_n_follow_trigger=59580,
                    wide_n_follow_reason="stop",
                    wide_n_fade_trigger=59581,
                    wide_n_fade_reason="target",
                )
            ]
        )
        v17 = pd.DataFrame(
            [
                dict(
                    date=self.day,
                    s=59400,
                    n_entry_s=59406,
                    n_long_trigger=np.nan,
                    n_short_trigger=np.nan,
                    n_long_stop=96,
                    n_short_stop=105,
                    n_long_reason="time",
                    n_short_reason="gap",
                )
            ]
        )
        with patch.object(audit, "_read", side_effect=[v15, v16]):
            candidates = audit.interior(audit.panel(None, v17))
        self.assertEqual(len(candidates), 2)
        v16, v17 = candidates.itertuples()
        self.assertEqual(
            (v16.first, v16.end, v16.side, v16.stop, v16.target), (992, 993, -1, 102.25, 95.75)
        )
        self.assertEqual((v17.first, v17.end, v17.side, v17.cut), (991, 1019, 1, 61190))
        self.assertTrue(v17.paired)

    def test_archive_indexing_and_missing_minute(self):
        with TemporaryDirectory() as name:
            home = Path(name)
            (home / "m3bars").mkdir()
            path = home / "m3bars" / f"{self.day}.npy"
            bars = np.array(
                [
                    [990, 100, 104, 97, 100],
                    [991, 100, 101, 98, 100],
                    [992, 100, 101, 97.75, 100],
                    [993, 100, 104, 98, 100],
                ]
            )
            np.save(path, bars)
            got = audit.collect(self.candidates, home)
            self.assertEqual(got.to_dict("records"), self.evidence.to_dict("records"))
            np.save(path, bars[[0, 1, 3]])
            missing = audit.collect(self.candidates, home)
            self.assertEqual(tuple(missing.iloc[0, -3:]), ("missing", -1, 0))
            bars[2, 2] = 99
            np.save(path, bars)
            with self.assertRaises(ValueError):
                audit.collect(self.candidates, home)

    def test_invalid_or_late_evidence(self):
        for changed in (
            dict(minute=990),
            dict(minute=993),
            dict(minute=991.5),
            dict(minute=np.nan),
            dict(barrier="missing", minute=-1),
            dict(barrier="none", deep=0),
            dict(barrier="invalid"),
            dict(deep=-1),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                audit.reconcile(self.candidates, self.evidence.assign(**changed))
        with self.assertRaises(ValueError):
            audit.reconcile(self.candidates, self.evidence.iloc[:0])
        with self.assertRaises(ValueError):
            audit.reconcile(
                self.candidates.assign(version=17),
                self.evidence.assign(version=17, barrier="target"),
            )

    def test_pairs_not_sides_and_strict_earlier_dates(self):
        frame = pd.concat(
            [
                self.candidates,
                self.candidates.assign(side=-1),
                self.candidates.assign(date="2026-01-05"),
                self.candidates.assign(paired=False, date="2025-03-04"),
                self.candidates.assign(s=3600),
            ]
        )
        evidence = pd.concat(
            [
                self.evidence,
                self.evidence.assign(side=-1),
                self.evidence.assign(date="2026-01-05"),
                self.evidence.assign(date="2025-03-04"),
                self.evidence.assign(s=3600, minute=-1, barrier="missing", deep=0),
            ]
        )
        checked = audit.reconcile(frame, evidence)
        self.assertEqual(
            audit.training(frame, checked, 16),
            dict(
                pairs=2,
                with_interior=2,
                checked=1,
                earlier=1,
                deep=1,
                sides_checked=2,
                sides_earlier=2,
            ),
        )
        self.assertEqual(audit.training(frame, checked, 16, cash=True)["pairs"], 1)

    def test_original_order_and_outcome_required(self):
        checked = audit.reconcile(self.candidates, self.evidence)
        orders = self.candidates[audit.KEY + ["reason", "entry_s"]].assign(
            policy="wide_full", scenario="normal", status="sent", net=12.53
        )
        result = audit.funded(orders, "wide_full", 16, checked)
        self.assertEqual(result["median_lead_s"], 70)
        self.assertEqual(result["first_stop_other_outcome_observed_net"], 12.53)
        for changed in (dict(entry_s=59407), dict(reason="stop")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                audit.funded(orders.assign(**changed), "wide_full", 16, checked)
