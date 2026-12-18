"""Offline checks using invented ES marks, tiny fits and a temporary release."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant import m5_verify as audit


def trade(s=57606, **kwargs):
    return (
        dict(
            date="2025-01-02",
            policy="stack",
            s=s,
            detector=1,
            side=1,
            quality="aligned",
            family="break",
            level="prior_day_high",
            price=4998,
            lo=4997.75,
            hi=4998.25,
            mark=5000,
            minutes=10,
            pts=5,
            risk=28.72,
            D=6,
            C=-1,
            structure=12,
            market=9,
            trees=6,
            entry_s=s + 6,
            entry=5001,
            stop=4996,
            stop_trigger_s=s + 9,
            exit_s=s + 12,
            exit=4995,
            reason="stop",
            gross=-30,
            cost=3.72,
            net=-33.72,
            balance=29966.28,
        )
        | kwargs
    )


def stats(sessions):
    return dict(
        n=0,
        attempts=0,
        unresolved=0,
        gaps=0,
        sessions=sessions,
        active=0,
        gross=0,
        cost=0,
        net=0,
        ending=30000,
        drawdown=0,
        per_day=0,
        ci=[0, 0],
        hit=None,
        hold=None,
        worst_day=0,
        frequency=0,
        per_fill=None,
        net_without_best_day=0,
    )


def table(*years):
    total = sum(audit.SESSIONS[y] for y in years)
    return {
        name: {k: stats(total) for k in audit.STRESS} | {y: stats(audit.SESSIONS[y]) for y in years}
        for name in audit.POLICIES
    }


def dump(path, obj):
    path.write_text(json.dumps(obj))


def release(root):
    src = root / "quant"
    docs = root / "docs"
    src.mkdir()
    docs.mkdir()
    files = [src / f"{name}.py" for name in [*audit.MODULES, "m5_revision"]]
    files.extend([docs / "m5-plan.md", docs / "m5-revision.md"])
    for p in files:
        p.write_text(p.name)
    for folder in ("fits", "revised"):
        (root / folder).mkdir()
        prev = "2020-01-01"
        for i, q in enumerate(audit.HALVES):
            day = min(d for d in audit.DAYS if prev <= d < q)
            sample = dict(n_train=100 + i, trained_through=day)
            cal = dict(through=day, prior=i, beta=[0.5, 0, 0], single=[1, 1, 1], cutoff=4)
            fit = dict(
                asof=q,
                calibration=cal if i else None,
                structure=dict(**sample, version="m5-structure-1", common={"10": -1, "30": -0.1}),
                market=dict(**sample, version="mes-market-5"),
                trees=dict(**sample, features=["minutes", "pts", "x_side_level"]),
            )
            dump(root / folder / f"{q}.json", fit)
            prev = q
    for filename in ("development.csv", "final.csv"):
        with (root / filename).open("w", newline="") as f:
            csv.DictWriter(f, fieldnames=trade().keys()).writeheader()
    dump(
        root / "validation.json",
        dict(
            development=table("2021", "2022", "2023"),
            validation=table("2024"),
            all=table("2021", "2022", "2023", "2024"),
        ),
    )
    record = dict(
        chosen="stack",
        qualified=False,
        eligible={},
        through="2024-12-31",
        source={p.name: audit.digest(p) for p in files},
        development={
            name: audit.digest(root / name) for name in ("development.csv", "validation.json")
        }
        | {"predictions-2024.parquet": "a" * 64},
        panels={
            f"{y}-{kind}.parquet": "b" * 64
            for y in range(2020, 2025)
            for kind in ("events", "grid")
        },
    )
    for folder in ("fits", "revised"):
        record[folder] = {
            p.name: audit.digest(p) for p in (root / folder).glob("*.json") if p.name < "2025"
        }
    for directory in (root, docs):
        dump(directory / ("selection.json" if directory == root else "m5-selection.json"), record)
    final = dict(
        table=table("2025", "2026"),
        chosen="stack",
        qualified=False,
        passed=False,
        m4=dict(normal=dict(net=612.45, sessions=484)),
        delta=dict(net=-612.45, per_day=-612.45 / 484, ci=[-2, 0]),
        hurdles=dict(
            sample=False,
            consistent=False,
            stress=False,
            interval=False,
            drawdown=True,
            resolved=True,
            beats_m4=False,
        ),
    )
    dump(root / "final.json", final)
    (root / "report.html").write_text("<title>Sample</title>")
    for k in (
        "coverage.json",
        "accuracy.json",
        "density.json",
        "fixed.json",
        "ablation.json",
        "seconds.json",
        "pilot.json",
        "pilot.csv",
    ):
        (root / k).write_text("{}")
    hashes = {name: audit.digest(root / name) for name in audit.REQUIRED}
    dump(root / "sha256.json", hashes)
    return hashes


class Account(unittest.TestCase):
    def test_execution_and_calendar(self):
        audit.account([trade()])
        audit.account([trade(s=80102, date="2021-06-28")])
        for changes in (
            dict(date="2025-01-01"),
            dict(date="2025-03-17"),
            dict(date="2025-01-04"),
            dict(s=80102, date="2021-06-25"),
            dict(s=57601),
            dict(s=82200),
            dict(stop=4995),
            dict(stop_trigger_s=None),
            dict(exit_s=57617),
            dict(entry_s=57611),
            dict(reason="time"),
            dict(reason="target"),
            dict(risk=29),
            dict(gross=-31),
            dict(net=-33),
            dict(balance=30000),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.account([trade(**changes)])

    def test_locks_cooldown_and_missing_payoffs(self):
        second = trade(s=57918, balance=29932.56)
        audit.account([trade(), second])
        for first in (trade(reason="gap"), trade(exit_s=57619)):
            with self.assertRaises(ValueError):
                audit.account([first, second])
        unknown = trade(
            reason="unresolved",
            exit_s=82800,
            exit=None,
            gross=None,
            net=None,
            cost=0,
            balance=30000,
        )
        audit.account([unknown])
        with self.assertRaises(ValueError):
            audit.account([unknown | {"net": 0}])
        canceled = trade(
            reason="cancel",
            entry=None,
            entry_s=None,
            stop=None,
            stop_trigger_s=None,
            exit=None,
            gross=0,
            net=0,
            cost=0,
            balance=30000,
        )
        audit.account([canceled, trade(s=57620)])

    def test_policy_specific_directions(self):
        params = {
            "2025-01-01": dict(
                beta=[0.5, 0, 0], single=[0.5, 1, 1], cutoff=8, common={"10": -1, "30": -0.1}
            )
        }
        for name in ("stack", "revision", "structure"):
            audit.forecast(trade(policy=name), params)
            with self.assertRaises(ValueError):
                audit.forecast(trade(policy=name, D=6.1), params)
        audit.forecast(trade(policy="fade", D=None, C=None, side=-1), params)
        audit.forecast(trade(policy="active", D=9, C=0), params)
        for r in (
            trade(policy="fade", D=None, C=None),
            trade(policy="market", D=9, C=-1),
            trade(side=-1),
            trade(C=1),
            trade(C=-0.2),
            trade(minutes=30),
        ):
            with self.assertRaises(ValueError):
                audit.forecast(r, params)


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.hashes = release(self.root)
        source = patch.object(audit, "SOURCE", self.root / "quant")
        source.start()
        self.addCleanup(source.stop)

    def rewrite(self, name, obj):
        dump(self.root / name, obj)
        self.hashes[name] = audit.digest(self.root / name)
        dump(self.root / "sha256.json", self.hashes)

    def test_complete_package_and_change_to_asset(self):
        self.assertEqual(audit.verify(self.root)["ending"], 30000)
        (self.root / "report.html").write_text("edited")
        with self.assertRaisesRegex(ValueError, "report.html"):
            audit.verify(self.root)
        self.hashes["../outside"] = "0" * 64
        dump(
            self.root / "sha256.json",
            self.hashes | {"report.html": audit.digest(self.root / "report.html")},
        )
        with self.assertRaisesRegex(ValueError, "unsafe"):
            audit.verify(self.root)

    def test_incomplete_manifest(self):
        del self.hashes["report.html"]
        dump(self.root / "sha256.json", self.hashes)
        with self.assertRaisesRegex(ValueError, "manifest coverage"):
            audit.verify(self.root)

    def test_changed_fit_after_rehash(self):
        name = "revised/2026-07-01.json"
        fit = audit.read(self.root / name)
        fit["calibration"]["through"] = "2026-07-01"
        self.rewrite(name, fit)
        with self.assertRaisesRegex(ValueError, "calibration history"):
            audit.verify(self.root)
        name = "fits/2024-01-01.json"
        self.rewrite(name, {})
        with self.assertRaisesRegex(ValueError, "development fits"):
            audit.verify(self.root)

    def test_verdict_and_ledger_changes_after_rehash(self):
        final = audit.read(self.root / "final.json")
        final["passed"] = True
        self.rewrite("final.json", final)
        with self.assertRaisesRegex(ValueError, "final verdict"):
            audit.verify(self.root)
        final["table"]["fade"]["normal"]["drawdown"] = 100
        self.rewrite("final.json", final)
        with self.assertRaisesRegex(ValueError, "drawdown"):
            audit.verify(self.root)

    def test_qualification_excludes_diagnostics(self):
        validation = audit.read(self.root / "validation.json")
        for policy in ("active", "stack", "revision"):
            validation["development"][policy]["normal"].update(n=150, net=1)
            validation["validation"][policy]["normal"].update(n=50, net=1)
            validation["all"][policy]["both"].update(net=1)
        validation["all"]["revision"]["normal"]["ci"] = [1, 2]
        result = dict(chosen="revision", qualified=True, eligible={"stack": 0, "revision": 1})
        audit.selection(result, validation)
        validation["validation"]["revision"]["fees"]["unresolved"] = 1
        with self.assertRaisesRegex(ValueError, "qualification"):
            audit.selection(result, validation)
