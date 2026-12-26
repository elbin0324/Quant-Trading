"""Offline replay must agree with a batch reference and ignore unreleased marks."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import exchange_calendars as xc
import numpy as np
import pandas as pd

from quant.m28 import context, learning, structure
from quant.m28.learning import peers
from quant.m28.learning.model import VERSION
from quant.m29 import confirmation, forward


@unittest.skipUnless(os.getenv("M29_TAPE"), "set M29_TAPE to the private full-session tape")
class Archive(unittest.TestCase):
    def test_january_2025_replay(self):
        """Replay every clock using the actual frozen prior state, including a losing entry."""
        root = Path(__file__).resolve().parents[1]
        results = root / "artifacts/model29"
        kw = dict(
            date=20250102,
            annual=results / "history/annual.json",
            peer_state=results / "validation/peer_state.json",
            snapshots=root / "data/m2",
            cboe=root / "data/m14cboe",
        )
        with np.load(os.environ["M29_TAPE"], allow_pickle=False) as tape:
            idx = np.searchsorted(tape["dates"], kw["date"])
            data = {k: tape[k][idx - 40 : idx + 1] for k in tape.files}

        def signals(name):
            frame = pd.read_csv(results / "recent" / (name + ".csv.gz"))
            return frame.loc[frame.day == idx].set_index("t")

        votes = signals("changes")
        primary = signals("opportunities")
        both = signals("combined_proposals")
        self.assertEqual((len(votes), len(primary), len(both)), (16, 10, 10))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prefix.npz"
            np.savez(src, **data)
            for t in learning.TIMES:
                minute = 571 + t
                clock = f"{minute // 60:02}:{minute % 60:02}"
                x = forward.replay(source=src, as_of=clock, **kw)
                self.assertEqual(x["vote"], votes.side.get(t, 0))
                self.assertEqual(x["primary"], primary.side.get(t, 0))
                self.assertEqual(x["combined"], both.side.get(t, 0))
                self.assertEqual(x["exit_long"], x["vote"] == -1)
                self.assertEqual(x["exit_short"], x["vote"] == 1)
                if t in primary.index:
                    side = "long" if x["primary"] > 0 else "short"
                    self.assertAlmostEqual(x[f"adjusted_{side}"], primary.forecast[t], places=9)
                    self.assertAlmostEqual(x["reference_cost"], primary.cost_est[t], places=9)
                if t == 14:
                    self.assertEqual(x["reason"], "awaiting_confirmation")
                if t == 19:
                    self.assertEqual(x["reason"], "below_cost")
            with self.assertRaisesRegex(ValueError, "immediately preceding"):
                forward.replay(
                    source=src,
                    as_of="10:55",
                    **(kw | dict(peer_state=results / "history/peer_state.json")),
                )


class Forward(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = self.root = Path(directory.name)
        self.kw = dict(
            source=root / "prefix.npz",
            date=20240103,
            annual=root / "annual.json",
            peer_state=root / "state.json",
            snapshots=root,
            cboe=root,
        )
        s = xc.get_calendar("XNYS", start="2023-10-01", end="2024-01-04").schedule
        d = s.index[(s.close - s.open).dt.total_seconds() == 390 * 60]
        dates = d[-43:].strftime("%Y%m%d").to_numpy(dtype=int)
        n = len(dates)
        bars = np.full((n, 390, 5), 200.0)
        bars[:, :, :4] += (np.arange(390) % 2)[:, None] * 0.12
        bars[:, :, 4] = 120000
        self.data = dict(
            dates=dates,
            bars=bars,
            valid=np.ones((n, 390), bool),
            **{k: np.full(n, 200.0) for k in ("prev", "prev5", *structure.LEVELS)},
        )
        np.savez(self.kw["source"], **self.data)
        for item in ("VIX", "VIX3M", "VVIX", "SKEW"):
            (root / f"{item}_History.csv").write_text(
                "DATE,CLOSE\n01/02/2024,21\n01/03/2024,8\n", encoding="utf-8"
            )
        sec = np.arange(peers.OPEN, peers.OPEN + 390 * 60, 3)
        prices = np.column_stack([3500 + np.sin(sec / period) for period in (480, 213, 315, 180)])
        self.rows = np.column_stack([sec, prices])
        self.snapshot = root / "2024-01-03.npy"
        np.save(self.snapshot, self.rows)
        self.prior = dict(
            version=peers.VERSION,
            last=20240102,
            names=[f"{x}_{w}" for x in ("nq", "rty") for w in (10, 30, 390)],
            moments=np.tile([77, 0.00003, 0.00001, 0.00002], (40, 3, 1)).tolist(),
            gram=np.eye(6).tolist(),
            rhs=[0.8, 0.3, 0.4, -0.1, 0, 0.1],
            lag=1,
            include_vix=False,
            mask_roll=True,
        )
        peers.save_state(self.kw["peer_state"], self.prior)
        self.save_model(0.25)

    def save_model(self, direction):
        self.model = {
            "2024": dict(
                version=VERSION,
                year=2024,
                training_last=20231229,
                variant="integrated",
                columns=["session_move", "c_vix", "z_defense"],
                mean=[0.0] * 3,
                scale=[1.0] * 3,
                slope=[1.0] * 2,
                distribution=[],
                coef=[[0, 0, c, 0, 0, 0] for c in (0.002, 0.01, 0.003)],
                intercept=[0.0, 0.0, direction, 0.0, 0.0, 0.0],
            )
        }
        learning.save_models(self.kw["annual"], self.model)

    def at(self, clock, **kwargs):
        return forward.replay(as_of=clock, **(self.kw | kwargs))

    def test_settled_prefix_is_invariant(self):
        with patch.object(learning, "make_labels", side_effect=AssertionError):
            first = self.at("09:45")
            self.assertEqual(first["reason"], "awaiting_confirmation")
            self.assertTrue(first["exit_short"])
            actual = self.at("09:50")
            self.assertEqual((actual["t"], actual["primary"], actual["combined"]), (19, 1, 1))
            self.assertNotEqual(actual["peer_adjustment_long"], 0.0)
            self.assertEqual(actual["fees"]["model_position_risk"], 75.0)
            self.assertEqual(actual["fees"]["auction_position_risk"], 150.0)
            # All SPY observations after 09:49:59, peers after 09:48:59 and same-day VIX.
            self.data["bars"][-2, 20:] = np.nan
            self.data["valid"][-2, 20:] = False
            self.data["bars"][-1] = -100.0
            np.savez(self.kw["source"], **self.data)
            self.rows[self.rows[:, 0] >= peers.OPEN + 19 * 60, 1:] = 1000
            np.save(self.snapshot, self.rows)
            (self.root / "VIX_History.csv").write_text("DATE,CLOSE\n01/02/2024,21\n")
            self.assertEqual(self.at("09:50"), actual)
            missing = self.at("09:50", snapshots=None)
            self.assertEqual(missing["peer_adjustment_long"], 0.0)
            self.assertEqual(missing["raw_long"], actual["raw_long"])

    def test_readiness_and_clock(self):
        self.assertEqual(self.at("09:51")["reason"], "off_grid")
        self.assertEqual(self.at("15:30")["primary"], 1)
        late = self.at("15:35")
        self.assertTrue(late["exit_short"])
        self.assertEqual((late["primary"], late["combined"]), (0, 0))
        with self.assertRaises(ValueError):
            self.at("09:30")
        self.data["valid"][-2, 12] = False
        np.savez(self.kw["source"], **self.data)
        self.assertEqual(self.at("10:00")["reason"], "missing_bar")
        with self.assertRaisesRegex(ValueError, "gap"):
            self.at("16:00", save_next=self.root / "blocked.json")

    def test_no_skipped_sessions_or_stale_states(self):
        with self.assertRaisesRegex(ValueError, "immediately preceding"):
            self.at("09:50", date=20240104)
        with self.assertRaisesRegex(ValueError, "16:00"):
            self.at("09:50", save_next=self.root / "blocked.json")
        np.savez(self.kw["source"], **{k: np.delete(v, -3, 0) for k, v in self.data.items()})
        with self.assertRaisesRegex(ValueError, "XNYS"):
            self.at("09:50")

    def test_auction_veto_and_primary_priority(self):
        # Fixed envelope, upside excursion, then a failure back inside it.
        b = self.data["bars"][-2]
        for sl, price in [(slice(15), 195), (slice(15, 30), 205), (slice(30, 35), 210)]:
            b[sl, :4] = price
        np.savez(self.kw["source"], **self.data)
        x = self.at("10:10", snapshots=None)
        self.assertLess(x["auction_failure"], -0.60)
        self.assertTrue(x["auction_veto"])
        self.assertEqual((x["primary"], x["combined"], x["combined_source"]), (1, 1, "model"))
        self.save_model(0.0)
        x = self.at("10:10", snapshots=None)
        self.assertEqual((x["primary"], x["combined"], x["combined_source"]), (0, -1, "auction"))

    def test_end_of_day_update_matches_two_day_batch(self):
        p = learning.make_panel(
            self.data,
            structure.build(
                self.data["dates"],
                self.data["bars"],
                self.data["valid"],
                levels={k: self.data[k] for k in structure.LEVELS},
            ),
            context.build(self.data, self.root)[0],
        )
        p = learning.Panel(
            p.dates[-2:],
            p.times,
            p.valid[-2:],
            p.spot[-2:],
            p.risk[-2:],
            {k: v[-2:] for k, v in p.features.items()},
            p.groups,
            p.y[-2:],
        )
        raw = learning.predict(p, self.model).raw[:, :, 2]
        marks, _ = peers.marks(self.root, p.dates)
        q, _ = peers.score(p, raw, marks, prior=self.prior, mask_roll=True)
        votes, allowed, _ = confirmation.signals(p, q, "repeat")
        path = self.root / "next.json"
        self.assertEqual(self.at("16:00", save_next=path)["state_through"], 20240103)
        self.assertEqual(peers.load_state(self.kw["peer_state"]), self.prior)
        with self.assertRaises(FileExistsError):
            self.at("16:00", save_next=path)
        for i, state in enumerate((self.kw["peer_state"], path)):
            x = self.at("10:00", date=int(p.dates[i]), peer_state=state)
            np.testing.assert_allclose(
                [x["adjusted_long"], x["adjusted_short"]], q[i, 3], atol=1e-10
            )
            self.assertEqual(x["primary"], int(votes[i, 3] * allowed[i, 3]))
