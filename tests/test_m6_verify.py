"""Independent Model 6 release checks using a temporary package and invented marks."""

import csv
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant import m6_verify as audit

DAY = "2025-01-02"


def trade(s=57603, **changes):
    return (
        dict.fromkeys(audit.OPTIONAL)
        | dict(
            date=DAY,
            policy="touch",
            scenario="normal",
            s=s,
            level="prior_cash_high",
            price=5000,
            lo=4999.75,
            hi=5000.25,
            mark=5000,
            atr=1.9,
            pts=4,
            d=1,
            quality="aligned",
            plan="touch",
            side=-1,
            trigger_s=s,
            entry_s=s + 6,
            entry=5000.25,
            stop=5004.25,
            exit_s=s + 600,
            exit=4994.75,
            reason="time",
            gross=27.5,
            risk=23.72,
            cost=3.72,
            net=23.78,
            balance=30023.78,
        )
        | changes
    )


def skipped(s=57603, **changes):
    return (
        trade(
            s,
            policy="sweep",
            plan="sweep",
            reason="skip",
            trigger_s=None,
            entry=None,
            entry_s=None,
            stop=None,
            exit=None,
            exit_s=s + 240,
            cost=0,
            gross=0,
            net=0,
            balance=30000,
        )
        | changes
    )


def empty(sessions, **changes):
    return (
        dict(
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
        | changes
    )


def csv_file(path, rows=()):
    with gzip.open(path, "wt", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(trade()))
        writer.writeheader()
        writer.writerows(rows)


class Ledger(unittest.TestCase):
    def test_decision_and_tie_break(self):
        tie = trade(policy="engine", score=1) | dict.fromkeys(audit.EV, 1)
        audit.decision(tie)
        cold = tie | dict.fromkeys(audit.EV, -1) | dict(score=-1)
        audit.decision(cold | dict(policy="rank"))
        audit.decision(cold | dict(policy="fast", ev_retest=40))
        for row in (
            cold,
            tie | dict(plan="delay"),
            tie | dict(side=1),
            tie | dict(score=2),
            tie | dict(ev_break=2),
            trade(policy="strike", plan="retest"),
            trade(score=2),
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                audit.decision(row)

    def test_clock_fees_direction_and_stops(self):
        audit.attempt(trade())
        audit.attempt(trade(policy="cash"))
        audit.attempt(trade(policy="delay", plan="delay", trigger_s=57633, entry_s=57639))
        audit.attempt(trade(scenario="both", entry_s=57615, risk=26.22, cost=6.22, net=21.28))
        audit.attempt(trade(reason="stop", exit_s=57618, stop_trigger_s=57615))
        audit.attempt(trade(reason="time", stop_trigger_s=58202))
        for updates in (
            dict(date="2025-01-01"),
            dict(date="2025-03-17"),
            dict(date="2021-06-25", s=80104),
            dict(policy="put"),
            dict(policy="cash", level="prior_cash_low"),
            dict(trigger_s=57604),
            dict(entry_s=57608),
            dict(entry_s=57619),
            dict(scenario="delay"),
            dict(atr=2.01),
            dict(stop=5004.5),
            dict(net=23),
            dict(reason="stop"),
            dict(reason="target"),
            dict(exit_s=58199),
            dict(stop_trigger_s=58200),
            dict(exit=4994.8),
            dict(exit_s=57618, reason="stop", stop_trigger_s=57616),
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                audit.attempt(trade(**updates))

    def test_structural_barriers_and_no_fill(self):
        sweep = trade(
            policy="sweep",
            plan="sweep",
            trigger_s=57609,
            entry_s=57615,
            reason="target",
            target=4994.25,
            target_trigger_s=57700,
            exit_s=57703,
        )
        audit.attempt(sweep)
        breakout = trade(
            policy="break",
            plan="break",
            d=-1,
            stop=5000,
            target=4988.25,
            trigger_s=57626,
            entry_s=57632,
            stop_trigger_s=57632,
            reason="stop",
            exit_s=57635,
        )
        audit.attempt(breakout)
        audit.attempt(skipped())
        audit.attempt(skipped(reason="cancel", trigger_s=57840))
        audit.attempt(
            trade(
                reason="unresolved",
                gross=None,
                net=None,
                cost=0,
                exit_s=82800,
                exit=None,
                balance=30000,
            )
        )
        for r in (
            sweep | dict(stop_trigger_s=57635),
            sweep | dict(target=4994),
            sweep | dict(target_trigger_s=57701),
            breakout | dict(reason="trail"),
            breakout | dict(stop=5001),
            skipped(cost=3.72),
            skipped(trigger_s=57644),
            skipped(exit_s=57844),
            skipped(reason="cancel", trigger_s=57843),
        ):
            with self.subTest(r=r), self.assertRaises(ValueError):
                audit.attempt(r)

    def test_wait_reservation_locks_budget_and_trade_limits(self):
        waits = [skipped(57603 + 241 * i) for i in range(7)]
        audit.account(waits, empty(1, attempts=7), [DAY], "no cap on skips")
        audit.account(
            [trade()],
            empty(
                1,
                n=1,
                attempts=1,
                active=1,
                gross=27.5,
                cost=3.72,
                net=23.78,
                ending=30023.78,
                per_day=23.78,
                ci=[23.78, 23.78],
                hit=1,
                hold=594,
                worst_day=23.78,
                frequency=1,
                per_fill=23.78,
            ),
            [DAY],
            "cash",
        )
        for rows in (
            [skipped(), trade(s=57843)],
            [skipped(reason="cancel"), trade(s=58000)],
            [trade(reason="gap"), trade(s=58503)],
            [trade(), trade(s=58502)],
            [trade(s=57603 + 900 * i, balance=round(30000 + (i + 1) * 23.78, 2)) for i in range(4)],
        ):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "availability"):
                audit.account(rows, {}, [DAY], "overlap")
        loss = trade(
            reason="stop",
            stop_trigger_s=57690,
            exit_s=57693,
            exit=5055.25,
            gross=-275,
            net=-278.72,
            balance=29721.28,
        )
        with self.assertRaisesRegex(ValueError, "budget"):
            audit.account([loss, trade(s=58000)], {}, [DAY], "remaining risk")
        with self.assertRaisesRegex(ValueError, "balance"):
            audit.account([trade(balance=30023)], {}, [DAY], "cash")

    def test_paired_monthly_draws(self):
        # Frozen reference from m4_account.interval for the 484 scheduled sessions.
        days = sorted(d for d in audit.DAYS if d >= DAY)
        daily = {d: (i % 49 - 24) * 237 for i, d in enumerate(days) if i % 7 == 4}
        lo, hi = audit.interval(days, daily)
        self.assertAlmostEqual(lo, -0.957788527333963)
        self.assertAlmostEqual(hi, 1.4013908340248957)


def dump(path, obj):
    path.write_text(json.dumps(obj))


def release(root):
    for folder in ("fits", "docs", "quant"):
        (root / folder).mkdir()
    for name in audit.SOURCES:
        (root / name).write_text(name)
    for i, q in enumerate(audit.HALVES):
        day = max(d for d in audit.DAYS if d < q)
        cal = dict(
            asof=q,
            trained_through=day,
            n_train=i,
            plans={k: dict(beta=[0.3, 0.5]) for k in audit.PLANS},
        )
        dump(
            root / f"fits/{q}.json",
            dict(
                asof=q,
                trained_through=day,
                n_train=i + 1,
                calibration=cal if i else None,
                pickle_sha256="f" * 64,
            ),
        )
    (root / "report.html").write_text("<title>offline</title>")
    for part, (first, last) in audit.PERIODS.items():
        days = sorted(d for d in audit.DAYS if first <= d[:4] <= last)
        table = {p: {k: empty(len(days)) for k in audit.SCENARIOS} for p in audit.POLICIES}
        paired = {k: dict(net=0, per_day=0, ci=[0, 0]) for k in audit.PAIRS}
        csv_file(root / f"{part}.csv.gz")
        dump(root / f"{part}.json", dict(days=days, table=table, paired=paired, passed=False))
    record = dict(
        qualified=False,
        source={f: audit.digest(root / f) for f in audit.SOURCES},
        fits={f: audit.digest(root / f) for f in audit.FITS if f < "fits/2025"},
        files={f: audit.digest(root / f) for f in audit.FILES if not f.startswith("final")},
    )
    for name in ("selection.json", "docs/m6-selection.json"):
        dump(root / name, record)
    hashes = {k: audit.digest(root / k) for k in audit.REQUIRED}
    dump(root / "sha256.json", hashes)
    return hashes


class Package(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.hashes = release(self.root)
        mirror = patch.object(audit, "ROOT", self.root)
        mirror.start()
        self.addCleanup(mirror.stop)

    def replace(self, name, obj):
        dump(self.root / name, obj)
        self.hashes[name] = audit.digest(self.root / name)
        dump(self.root / "sha256.json", self.hashes)

    def test_integrity(self):
        self.assertEqual(audit.verify(self.root)["n"], 0)
        (self.root / "report.html").write_text("edited")
        with self.assertRaisesRegex(ValueError, "report.html"):
            audit.verify(self.root)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            audit.file_hash(self.root, "../another")
        del self.hashes["report.html"]
        dump(self.root / "sha256.json", self.hashes)
        with self.assertRaisesRegex(ValueError, "manifest coverage"):
            audit.verify(self.root)

    def test_fit_dates_weights_and_freeze_after_rehash(self):
        name = "fits/2026-07-01.json"
        fit = audit.read(self.root / name)
        self.replace(name, fit | dict(trained_through=fit["asof"]))
        with self.assertRaisesRegex(ValueError, "fit cutoff"):
            audit.verify(self.root)
        fit["calibration"]["plans"]["reject"]["beta"] = [0.5, 0.6]
        self.replace(name, fit)
        with self.assertRaisesRegex(ValueError, "weights"):
            audit.verify(self.root)
        self.replace("validation.json", {})
        with self.assertRaisesRegex(ValueError, "frozen files"):
            audit.verify(self.root)

    def test_altered_interval_stress_or_verdict(self):
        final = audit.read(self.root / "final.json")
        self.replace("final.json", final | dict(passed=True))
        with self.assertRaisesRegex(ValueError, "verdict"):
            audit.verify(self.root)
        final["paired"]["engine-touch"]["ci"][0] = -1
        self.replace("final.json", final)
        with self.assertRaisesRegex(ValueError, "engine-touch interval"):
            audit.verify(self.root)
        final["table"]["engine"]["both"]["drawdown"] = 90
        self.replace("final.json", final)
        with self.assertRaisesRegex(ValueError, "drawdown"):
            audit.verify(self.root)

    def test_scenario_invariance(self):
        path = self.root / "final.csv.gz"
        csv_file(path, [trade(), trade(scenario="fees", entry_s=57610)])
        with self.assertRaisesRegex(ValueError, "different path"):
            audit.ledger(path, [DAY])
        engine = trade(policy="engine", score=1) | dict.fromkeys(audit.EV, 1)
        csv_file(path, [engine, engine | dict(policy="rank", ev_delay=0.8)])
        with self.assertRaisesRegex(ValueError, "different forecasts"):
            audit.ledger(path, [DAY])

    def test_qualification_and_final_years(self):
        dev, val, final = [audit.read(self.root / f"{p}.json") for p in audit.PERIODS]
        for table in (dev, val, final):
            for stats in table["table"]["engine"].values():
                stats.update(n=150, net=3, ci=[1, 2])
        final["paired"]["engine-touch"]["ci"] = [0.1, 1]
        final["passed"] = True
        pnl = {DAY: 100, "2026-01-02": 200}
        args = (dict(qualified=True), dev, val, final)
        audit.gates(*args, pnl)
        with self.assertRaisesRegex(ValueError, "verdict"):
            audit.gates(*args, {DAY: 300})
        val["table"]["engine"]["delay"]["unresolved"] = 1
        with self.assertRaisesRegex(ValueError, "qualification"):
            audit.gates(*args, pnl)
