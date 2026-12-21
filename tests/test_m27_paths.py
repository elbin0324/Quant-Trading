"""Executable checks of V27 decision clocks, delayed exits and split exposure."""

import hashlib
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_paths, m21_traces, m27_paths
    from quant.m27_paths import Outcome, population, settlement, supplement

SEED, DAY = "2020-01-28", "2021-01-04"
S, BASE = 60000, 24000


def _raw(*, skip=(), side=1):
    delta = {15: 12, 18: 20, 21: 18, 24: 24, 27: 14, 30: 12, 33: -12, 36: 3, 39: 4, 75: 13}
    t = np.array([i for i in range(-195, 1900, 3) if i not in skip])
    p = (
        BASE + side * np.array([delta.get(i, i // 3 % 2 if i < 0 or i > 80 else 0) for i in t])
    ) / 4
    return np.column_stack((S + t, p, p, p, p))


def _event(day, *, response=False, collision=False):
    return dict(
        date=day,
        s=S + 60 * (response or collision),
        d=1,
        mark=BASE,
        r=24 if collision else 12,
        rule=1,
        level_tick=BASE - 3,
        band=3,
        sweep_s=S + 60 * collision,
        sweep_mark=BASE,
        kind="open" if collision else "pre",
        freeze_s=57600 if collision else 55800,
        high_tick=BASE - 3,
        low_tick=BASE - 20,
        atr_ticks=12 if collision else 6,
        current_atr=2,
        sweep_quality="aligned",
        quality="aligned",
        collision=0,
    )


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _archives(root):
    """Two overlapping source sets, one missing seed archive, one simultaneous decision."""
    raw = _raw()
    data = root / "data"
    (data / "m2").mkdir(parents=True)
    rows = []
    for day in (SEED, DAY):
        path = data / "m2" / f"{day}.npy"
        np.save(path, raw)
        rows.append(dict(date=day, sources=dict(m2=_digest(path))))
    for v in (23, 24):
        folder = root / f"model{v}"
        folder.mkdir()
        clocks = [_event(day, response=v == 23) for day in (SEED, DAY)]
        if v == 24:
            clocks.append(_event(DAY, collision=True))
        e = pd.DataFrame(clocks)
        p = pd.concat(
            [m21_paths.paths(day, raw, group, horizon=1800) for day, group in e.groupby("date")]
        )
        (folder / "coverage.json").write_text(json.dumps(rows))
        e.to_csv(folder / "events.csv.gz", index=False)
        p.to_csv(folder / "paths.csv.gz", index=False)
        selected = e[e.date == DAY] if v == 23 else e
        signals = selected[["date", "s"]].assign(full_side=1, base_side=0)
        m21_traces.record(selected, signals, folder / "traces.json.gz", data=data, horizon=1800)
        digest = {p.name: _digest(p) for p in folder.iterdir()}
        (folder / "sha256.json").write_text(json.dumps(digest))
    return data


@unittest.skipUnless(RESEARCH, "research extra")
class PairedClocks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = _archives(self.root)

    def test_priority_and_full_recovery(self):
        e, p = population(self.root)
        self.assertEqual(e.phase.tolist(), ["sweep", "response", "sweep", "sweep"])
        self.assertEqual(e.r.tolist(), [12, 12, 12, 24])
        self.assertEqual(len(p), 16)
        seed = supplement(self.root, data=self.data)
        self.assertEqual([(x[0], x[1]) for x in m21_traces.readback(seed)], [(SEED, S + 60)])
        o = settlement(e.iloc[::-1], p.iloc[::-1], self.root)
        self.assertEqual(len(o), 16 * 11)
        self.assertIsNotNone(o[SEED, S + 60, 6, 1, 1, "trail"].touch)
        self.assertIsNone(o[DAY, S + 60, 6, 1, 1, "trail"].touch)
        self.assertNotIn((DAY, S, 6, 1, 1, "split"), o)

    def test_response_on_another_level_requires_a_simultaneous_breach(self):
        response = pd.DataFrame([_event(DAY, response=True)])
        winner = pd.DataFrame([_event(DAY)]).assign(kind="open", r=27, collision=1)
        m27_paths._origins(winner, response)
        with self.assertRaises(ValueError):
            m27_paths._origins(winner.assign(collision=0), response)
        with self.assertRaises(ValueError):
            m27_paths._origins(winner, response.assign(sweep_mark=BASE + 1))

    def test_unpriced_changed_or_incomplete_evidence_fails_closed(self):
        e, p = population(self.root)
        with self.assertRaises(FileNotFoundError):
            settlement(e, p, self.root)
        with self.assertRaises(ValueError):
            settlement(e, p.assign(early_due_s=p.early_due_s + 1), self.root)
        with self.assertRaises(ValueError):
            m27_paths._paired(e, p.iloc[:-1])
        with self.assertRaises(ValueError):
            m27_paths._paired(e, p.assign(early_net=np.nan))
        with self.assertRaises(ValueError):
            m27_paths._merge(np.array([[S, BASE]]), np.array([[S, BASE + 1]]))
        (self.data / "m2" / f"{SEED}.npy").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            supplement(self.root, data=self.data)

    def test_split_freezes_first_leg_only_after_fill_in_both_directions(self):
        for side in (-1, 1):
            raw = _raw(side=side)
            tape = (raw[:, :2] * (1, 4)).astype(int)
            p = m21_paths.paths(DAY, raw, pd.DataFrame([_event(DAY)]), horizon=1800)
            for row in p[p.side == side].itertuples(index=False):
                outcomes = {(q, m): v for q, m, v in m27_paths._branches(row, tape)}
                # +12 ticks at 15s sends the sale. The first unit actually
                # earns 18 or 14 ticks. The remaining two earn -12 or 4 each.
                if row.delay == 6:
                    ticks, peak, trough, finish, fee = -6, 66, -6, 33, 3 * 372
                else:
                    ticks, peak, trough, finish, fee = 22, 72, -10, 39, 3 * 622
                self.assertEqual(
                    outcomes[3, "split"],
                    Outcome(
                        ticks * 125 - fee,
                        ticks * 125,
                        S + finish,
                        False,
                        fee - trough * 125,
                        peak * 125 - fee,
                        (peak - trough) * 125,
                        S + 15,
                    ),
                )
                self.assertEqual(outcomes[1, "flat"].release, S + 15 + row.delay)
                self.assertEqual(outcomes[1, "static"].release, S + 24 + row.delay)

    def test_interruption_after_early_sale_halts_only_exposed_recipes(self):
        raw = _raw(skip=(24, 27, 30, 33))
        tape = (raw[:, :2] * (1, 4)).astype(int)
        p = m21_paths.paths(DAY, raw, pd.DataFrame([_event(DAY)]), horizon=1800)
        row = next(p[(p.side == 1) & (p.delay == 6)].itertuples(index=False))
        o = {(q, m): v for q, m, v in m27_paths._branches(row, tape)}
        self.assertFalse(o[2, "flat"].halt)
        self.assertEqual(o[2, "flat"].release, S + 21)
        self.assertTrue(o[2, "split"].halt)
        self.assertEqual(o[2, "split"].release, S + 42)
        self.assertEqual(o[2, "split"].net, o[1, "flat"].net + o[1, "trail"].net)
