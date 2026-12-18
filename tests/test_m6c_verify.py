"""Offline trigger replay with invented signals, including rehashed ledger changes."""

import csv
import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant import m6c_verify as audit
from quant.m6_verify import digest, interval
from tests.test_m6_verify import DAY, dump, empty, trade


def offer(s=57603, plan="touch", wait=0, score=1):
    t = s + wait
    return dict(
        date=DAY,
        s=s,
        plan=plan,
        trigger=t,
        pts=4,
        score=score,
        threshold=0.5,
        window=(t >= 55800) + (t >= 66600),
    )


def write(path, fields, rows):
    with gzip.open(path, "wt", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: row[k] for k in fields} for row in rows)


def order(selected, scenario="normal"):
    fee = 6.22 if scenario in ("fees", "both") else 3.72
    net = round(27.5 - fee, 2)
    t = selected["trigger"]
    return trade(
        **{k: v for k, v in selected.items() if k != "trigger"},
        policy="pace",
        trigger_s=t,
        trigger_mark=5000,
        scenario=scenario,
        entry_s=t + (12 if scenario in ("delay", "both") else 6),
        cost=fee,
        risk=20 + fee,
        net=net,
        balance=30000 + net,
    )


class Chronology(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def replay(self, offers, selected):
        path = self.root / "offers.csv.gz"
        write(path, audit.OFFERS, offers)
        with patch.object(audit, "CALENDAR", [DAY]):
            days = [dict(date=DAY, status="eligible", offers=len(offers))]
            pool = audit.candidates(path, days)
        return audit.replay([DAY], pool, selected, "normal")

    def test_threshold_ties_and_clock(self):
        early = offer(55770, score=0.5)
        winner = offer(55770, "delay", 30)
        others = [offer(55802, score=0.9), offer(55770, "reject", 30), offer(57903, score=2)]
        options = [*others, early, winner]
        self.assertEqual(self.replay(options, [order(winner)]), [0, 1, 0, 0])
        for wrong in [early, *others]:
            with self.assertRaisesRegex(ValueError, "selection"):
                self.replay(options, [order(wrong)])
        with self.assertRaisesRegex(ValueError, "trigger window"):
            self.replay([early, winner | dict(window=0)], [])
        with self.assertRaisesRegex(ValueError, "threshold"):
            self.replay([*options, offer(59003) | dict(threshold=0.4)], [])

    def test_fresh_contact_risk_and_locks(self):
        first = offer(54903)
        stale = offer(55802, "delay", 30)
        last = offer(66603)
        offers = [last, stale, offer(55802, score=0), first]
        self.assertEqual(self.replay(offers, [order(first), order(last)]), [0, 0, 1, 0])
        for reason, closes in (("gap", 1), ("cancel", 0), ("unresolved", 0)):
            counts = self.replay(offers, [order(first) | dict(reason=reason)])
            self.assertEqual(counts[closes], 1)
        self.assertEqual(self.replay(offers, [order(first) | dict(gross=-275)]), [0, 1, 0, 0])
        with self.assertRaisesRegex(ValueError, "missing order"):
            self.replay(offers, [order(first)])

    def calibration(self, scores):
        path = self.root / "calibration.csv.gz"
        days = [d for d in audit.CALENDAR if d.startswith("2024-10")]
        samples = [
            offer(s, score=v) | dict(year=2025, date=d)
            for d, peak in zip(days, scores)
            for s, v in [(57603, peak), (57803, -1)]
        ]
        write(path, audit.CALIBRATION, samples)
        return path

    def test_threshold_uses_prior_peaks_and_excludes_today(self):
        path = self.calibration(range(20))
        peaks = {(2025, 1, DAY): 100}
        audit.verify_thresholds(path, peaks.copy(), {(DAY, 1): 4.75})
        with self.assertRaisesRegex(ValueError, "threshold"):
            audit.verify_thresholds(path, peaks.copy(), {(DAY, 1): 5})
        path = self.calibration(range(19))
        with self.assertRaisesRegex(ValueError, "insufficient"):
            audit.verify_thresholds(path, peaks, {(DAY, 1): 4.5})

    def test_release_and_rehashed_changes(self):
        self.calibration([0.5] * 20)
        days = []
        for d in audit.CALENDAR:
            try:
                audit.session(d)
                status = "eligible" if d == DAY else "no_signal"
            except ValueError:
                status = "roll"
            days.append(dict(date=d, status=status, offers=int(d == DAY)))
        stages = {}
        ledger = [order(offer(), k) for k in audit.SCENARIOS]
        for name, (start, end) in audit.PERIODS.items():
            dates = [d for d in audit.CALENDAR if start <= d[:4] <= end]
            n = len(dates)
            stages[name] = {}
            for k in audit.SCENARIOS:
                year_stats = {}
                for y in {d[:4] for d in dates}:
                    m = sum(d.startswith(y) for d in dates)
                    year_stats[y] = dict(
                        counts=[m, 0, 0, 0], scheduled=m, trades=0, coverage=0, frequency=0, net=0
                    )
                stages[name][k] = empty(
                    n,
                    counts=[n, 0, 0, 0],
                    coverage=0,
                    worst60=0,
                    plans={},
                    windows=[0, 0, 0],
                    annual=year_stats,
                )
            if DAY in dates:
                for row in ledger:
                    net = row["net"]
                    stats = stages[name][row["scenario"]]
                    year = stats["annual"][DAY[:4]]
                    m = year["scheduled"]
                    year.update(
                        counts=[m - 1, 1, 0, 0], trades=1, coverage=1 / m, frequency=1 / m, net=net
                    )
                    stats.update(
                        plans={"touch": 1},
                        windows=[0, 1, 0],
                        coverage=1 / n,
                        attempts=1,
                        n=1,
                        active=1,
                        gross=row["gross"],
                        cost=row["cost"],
                        net=net,
                        per_day=net / n,
                        per_fill=net,
                        hit=1,
                        ending=row["balance"],
                        hold=row["exit_s"] - row["entry_s"],
                        frequency=1 / n,
                        counts=[n - 1, 1, 0, 0],
                        ci=interval(dates, {DAY: round(100 * net)}),
                    )
        write(self.root / "offers.csv.gz", audit.OFFERS, [offer()])

        def package():
            dump(self.root / "summary.json", dict(days=days, stages=stages, frequency_pass=False))
            write(self.root / "ledger.csv.gz", audit.LEDGER, ledger)
            dump(self.root / "sha256.json", {f: digest(self.root / f) for f in audit.FILES})
            audit.verify(self.root)

        package()
        ledger[0]["score"] += 1
        with self.assertRaisesRegex(ValueError, "selection"):
            package()
        ledger[0]["score"] -= 1
        ledger[0]["net"] += 1
        with self.assertRaisesRegex(ValueError, "trade cash"):
            package()
        ledger[0]["net"] -= 1
        stages["final"]["normal"]["counts"][0] += 1
        with self.assertRaisesRegex(ValueError, "daily trade counts"):
            package()
