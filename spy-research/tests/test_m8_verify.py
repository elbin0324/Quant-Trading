"""Independent Model 8 verification with invented offers, fills and rehashed changes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant import m8_verify as audit
from quant.m6_verify import digest, interval, session
from tests.test_m6_verify import dump
from tests.test_m6c_verify import write
from tests.test_m7_verify import DAY, order, stats


def offer(day=DAY, q=0.625):
    row = dict(
        date=day,
        s=57603,
        plan="sweep",
        trigger=57624,
        window=1,
        pts=6,
        cue=-1,
        drift=1,
        magnitude=1,
        **dict.fromkeys(audit.FLAGS, 0),
    )
    for name in audit.NAMES:
        row["q_" + name] = q
        row[name] = (2 * q - 1) * 30
        row[name + "_limit"] = 0
    return row


class Forecast(unittest.TestCase):
    def test_nested_updates_require_actual_support(self):
        base = offer()
        audit.forecast(base)
        changed = dict(q_changes=0.75, changes=15)
        known = base | dict(o_known=1, o_zero=1)
        audit.forecast(known | changed | dict(o_prev=1))
        for row in (base, known):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                audit.forecast(row | changed)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            audit.forecast(known | changed | dict(o_prev=1), {"changes"})

    def test_invalid_forecast_or_clocks(self):
        for changes in (
            dict(q_clock=0.5),
            dict(pts=6.25),
            dict(reaction=0),
            dict(magnitude=0),
            dict(drift=0.5),
            dict(cue=0),
            dict(o_known=1),
            dict(o_prev=1),
            dict(o_known=1, o_term=1, s=56070, trigger=56101),
            dict(o_known=1, o_term=1, o_prev=1, s=56370, trigger=56401),
            dict(o_known=1, o_term=1, s=79170, trigger=79200, window=2),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.forecast(offer() | changes)


def make_fits(root):
    files = {}
    for name in (
        "docs/m8-plan.md",
        "quant/m8_learn.py",
        "quant/m8_options.py",
        "quant/m8_account.py",
        "tools/m8_train.py",
        "tools/m8_panel.py",
        "tools/m8_study.py",
    ):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(name)
        files[name] = digest(root / name)
    (root / "fits").mkdir()
    for year in audit.YEARS:
        cutoff = f"{year - 1}-10-01"
        latest = max(day for day in audit.DAYS if day < cutoff)
        n = year - 2020
        model = dict(year=year, cutoff=cutoff, latest=latest, n=n, unresolved=0)
        for key in ("magnitude", *audit.NAMES):
            model[key] = dict(
                n=n, fields=["example"], mean=[0], center=[0], scale=[1], intercept=0, coef=[0]
            )
        dump(root / f"fits/{year}.json", model)
        if year <= 2023:
            files[f"artifacts/model8/fits/{year}.json"] = digest(root / f"fits/{year}.json")
    for name in ("freeze.json", "docs/m8-freeze.json"):
        dump(root / name, dict(primary="reaction", hashes=files))


def orders():
    for name in (*audit.NAMES, *audit.CONTROLS):
        for scenario in audit.SCENARIOS if name in audit.NAMES else ("normal",):
            # The cue fades a rising approach while the model expects a gain.
            yield order(
                "linear" if name == "cue" else "blend",
                scenario,
                policy=name,
                forecast=7.5,
                q=0.625,
                score=7.5 - 3.72,
            )


def report(ledger, offers):
    calendar = []
    for day in audit.CALENDAR:
        try:
            session(day)
        except ValueError:
            status = "roll"
        else:
            status = "eligible" if day in offers else "no_signal"
        calendar.append(dict(date=day, status=status, offers=int(day in offers)))
    periods, evidence = {}, {}
    for period, (first, last) in audit.PERIODS.items():
        dates = [day for day in audit.CALENDAR if first <= day[:4] <= last]
        table = periods[period] = {}
        checks = evidence[period] = dict(controls={}, comparisons={})
        for r in ledger:
            summary = stats(dates, r)
            summary.update(
                lost=int(summary["net"] < 0),
                stops=int(summary["net"] < 0),
                flipped=0,
                net_without_best_two=min(0, summary["net"]),
                predicted=round(r["side"] * r["forecast"] - r["cost"], 2) if summary["n"] else 0,
            )
            table.setdefault(r["policy"], {})[r["scenario"]] = summary
        for name in audit.NAMES[1:]:
            checks["comparisons"][name] = {
                key: dict(change=0, ci=[0, 0]) for key in ("normal", "both")
            }
        for name in audit.CONTROLS:
            net = table[name]["normal"]["net"]
            delta = round(table["reaction"]["normal"]["net"] - net, 2)
            checks["controls"][name] = dict(
                change=delta, matched=net, ci=interval(dates, {DAY: round(delta * 100)})
            )
    gates = dict(
        cadence=False,
        resolved=True,
        years=False,
        stress=False,
        drawdown=True,
        net_bound=False,
        control_bound=False,
        development=True,
        validation=False,
    )
    return dict(primary="reaction", periods=periods, evidence=evidence, gates=gates, days=calendar)


class Package(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        make_fits(self.root)
        calibration, signals = [], []
        for year in (2021, 2022, 2023):
            days = sorted(d for d in audit.DAYS if d.startswith(f"{year - 1}-10"))[:20]
            for day in days:
                calibration.append(offer(day, 0.5) | dict(year=year))
                if year > 2021:
                    signals.append(offer(day, 0.5))
        self.signals = signals + [offer()]
        self.calibration = calibration
        self.rows = list(orders())
        self.report = report(self.rows, {r["date"] for r in self.signals})

    def verify(self):
        write(self.root / "calibration.csv.gz", audit.CALIBRATION, self.calibration)
        write(self.root / "offers.csv.gz", audit.OFFERS, self.signals)
        write(self.root / "ledger.csv.gz", [*audit.LEDGER, "trigger_s"], self.rows)
        dump(self.root / "summary.json", self.report)
        dump(self.root / "sha256.json", {k: digest(self.root / k) for k in audit.FILES})
        with patch.object(audit, "ROOT", self.root):
            audit.verify(self.root)

    def test_full_replay_and_rehashed_orders(self):
        self.verify()
        self.rows[0]["balance"] += 1
        with self.assertRaisesRegex(ValueError, "balance"):
            self.verify()
        self.rows[0]["balance"] -= 1
        self.rows[0]["q"] = 0.5
        with self.assertRaisesRegex(ValueError, "selected forecast"):
            self.verify()

    def test_signal_limits_and_flat_drift(self):
        self.signals[-1]["clock_limit"] = 1
        with self.assertRaisesRegex(ValueError, "threshold"):
            self.verify()
        self.signals[-1]["clock_limit"] = 0
        self.signals[-1]["drift"] = 0
        with self.assertRaisesRegex(ValueError, "selected forecast"):
            self.verify()
        self.signals[-1]["drift"] = 1
        self.calibration[-1]["pts"] = 6.25
        with self.assertRaisesRegex(ValueError, "calibration identity"):
            self.verify()

    def test_source_lock_and_chronology(self):
        source = self.root / "quant/m8_learn.py"
        source.write_text("changed")
        with self.assertRaisesRegex(ValueError, "m8_learn"):
            self.verify()
        source.write_text("quant/m8_learn.py")
        path = self.root / "fits/2026.json"
        spec = audit.read(path)
        dump(path, spec | {"latest": spec["cutoff"]})
        with self.assertRaisesRegex(ValueError, "annual fit"):
            self.verify()

    def test_paired_controls_and_primary_gates(self):
        final = self.report["evidence"]["final"]
        final["controls"]["long"]["ci"] = [1, 1]
        with self.assertRaisesRegex(ValueError, "paired interval"):
            self.verify()
        final["controls"]["long"]["ci"] = [0, 0]
        self.report["gates"]["control_bound"] = True
        with self.assertRaisesRegex(ValueError, "primary gates"):
            self.verify()
