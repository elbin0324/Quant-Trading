"""Model 7 verification on synthetic prices, forecasts, offers and ledgers."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quant import m7_verify as audit
from quant.m6_verify import digest, interval
from tests.test_m6_verify import dump, empty
from tests.test_m6c_verify import write

DAY = "2023-01-03"


def signal(s=57603, plan="sweep", amount=6.25):
    t = s + 21
    return dict(
        date=DAY,
        s=s,
        plan=plan,
        trigger=t,
        window=(t >= 55800) + (t >= 66600),
        pts=6,
        blend=amount,
        linear=-amount,
        trees=3 * amount,
        blend_limit=0,
        linear_limit=0,
        trees_limit=0,
    )


def order(model="blend", scenario="normal", **changes):
    r = signal()
    fee = 622 if scenario in ("fees", "both") else 372
    delay = 12 if scenario in ("delay", "both") else 6
    side = 1 if r[model] > 0 else -1
    cents = side * 3750 - fee
    return (
        r
        | dict(
            policy=model,
            scenario=scenario,
            trigger_s=r["trigger"],
            trigger_mark=4999.5,
            atr=1,
            level="prior_cash_high",
            price=5000,
            lo=4999.75,
            hi=5000.25,
            mark=5000,
            d=1,
            quality="aligned",
            score=abs(r[model]) - 3.72,
            threshold=0,
            side=side,
            risk=(3000 + fee) / 100,
            entry_s=r["trigger"] + delay,
            entry=5000,
            exit_s=57800 + delay // 2,
            exit=5007.5,
            stop=5000 - side * 6,
            target=5000 + side * 6,
            reason="target" if side == 1 else "stop",
            barrier_s=57800,
            gross=37.5 * side,
            net=cents / 100,
            cost=fee / 100,
            balance=(3000000 + cents) / 100,
        )
        | changes
    )


class Execution(unittest.TestCase):
    def test_signed_cash_mirror_and_reversal(self):
        for model in audit.NAMES:
            for scenario in audit.SCENARIOS:
                audit.attempt(order(model, scenario))
        # A delayed sale can lose despite an upper barrier firing first.
        audit.attempt(order(exit=4998, gross=-10, net=-13.72))
        for changes in (
            dict(side=-1),
            dict(trigger_s=57625),
            dict(atr=1.01),
            dict(stop=4993),
            dict(target=5005),
            dict(entry_s=57629),
            dict(exit_s=57802),
            dict(gross=36),
            dict(barrier_s=57630),
            dict(barrier_s=None),
            dict(pts=5.75),
            dict(plan="touch"),
            dict(s=80933, trigger=80958, trigger_s=80958, window=2),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.attempt(order(**changes))

    def test_exact_deadline_and_early_session_close(self):
        due = order()["entry_s"] + 5400
        audit.attempt(order(exit_s=due, barrier_s=due - 3))
        audit.attempt(order(exit_s=due, barrier_s=due - 2, reason="time"))
        with self.assertRaisesRegex(ValueError, "priority"):
            audit.attempt(order(exit_s=due, barrier_s=due - 3, reason="time"))
        late = dict(
            date="2021-06-25",
            window=2,
            s=78233,
            trigger=78254,
            trigger_s=78254,
            entry_s=78260,
            exit_s=80070,
            barrier_s=None,
            reason="time",
        )
        audit.attempt(order(**late))
        with self.assertRaisesRegex(ValueError, "exit delay"):
            audit.attempt(order(**(late | dict(exit_s=80080))))

    def test_interruptions(self):
        cancelled = order(
            reason="cancel",
            entry=None,
            entry_s=None,
            stop=None,
            target=None,
            exit=None,
            barrier_s=None,
            gross=0,
            cost=0,
            net=0,
            balance=30000,
        )
        audit.attempt(cancelled)
        audit.attempt(order(reason="gap", exit_s=82000))
        audit.attempt(
            order(
                reason="unresolved",
                exit_s=82800,
                exit=None,
                gross=None,
                cost=0,
                net=None,
                balance=30000,
            )
        )
        with self.assertRaisesRegex(ValueError, "cancelled cash"):
            audit.attempt(cancelled | dict(cost=3.72))


class Selection(unittest.TestCase):
    def test_prior_window_peaks(self):
        days = [d for d in audit.CALENDAR if d.startswith("2022-10")][:20]
        peaks = {(2023, "linear", 1, d): i for i, d in enumerate(days)}
        peaks[2023, "linear", 1, DAY] = 800
        audit.validate_limits(peaks, {("linear", 1, DAY): 4.75})
        with self.assertRaisesRegex(ValueError, "threshold"):
            audit.validate_limits(peaks, {("linear", 1, DAY): 5})
        del peaks[2023, "linear", 1, days[-1]]
        with self.assertRaisesRegex(ValueError, "insufficient"):
            audit.validate_limits(peaks, {})

    def test_development_precedence(self):
        def table(lo, coverage, unresolved=0):
            years = {i: dict(coverage=v, frequency=1.1) for i, v in enumerate(coverage)}
            return dict(
                normal=dict(annual=years, ci=[lo, 3], unresolved=0),
                both=dict(unresolved=unresolved),
            )

        full = table(1, [0.8, 0.8, 0.8])
        rich = table(2, [0.95, 0.95, 0.95])
        slightly_short = table(10, [0.9, 0.8, 0.79])
        fallback = table(15, [0.9, 0.9, 0.78])
        for expected, tables in (
            ("blend", (full, full, full)),
            ("linear", (full, rich, slightly_short)),
            ("linear", (slightly_short, full, fallback)),
            ("trees", (fallback, fallback, slightly_short)),
            ("blend", (full, table(9, [1, 1, 1], 1), fallback)),
            ("trees", tuple(table(i, [0.8, 0.8, 0.8], 1) for i in range(3))),
        ):
            self.assertEqual(audit.choose(dict(zip(audit.NAMES, tables))), expected)


def stats(days, r):
    n = len(days)
    by_year = {}
    for y in {d[:4] for d in days}:
        m = sum(d.startswith(y) for d in days)
        count = int(DAY.startswith(y))
        by_year[y] = dict(
            scheduled=m,
            trades=count,
            counts=[m - count, count, 0, 0],
            net=r["net"] * count,
            frequency=count / m,
            coverage=count / m,
        )
    if DAY not in days:
        return empty(
            n, longs=0, coverage=0, counts=[n, 0, 0, 0], plans={}, windows=[0, 0, 0], annual=by_year
        )
    return empty(
        n,
        attempts=1,
        n=1,
        longs=int(r["side"] == 1),
        active=1,
        coverage=1 / n,
        frequency=1 / n,
        counts=[n - 1, 1, 0, 0],
        plans={"sweep": 1},
        windows=[0, 1, 0],
        gross=r["gross"],
        cost=r["cost"],
        net=r["net"],
        ending=r["balance"],
        per_fill=r["net"],
        per_day=r["net"] / n,
        hit=int(r["net"] > 0),
        worst_day=min(0, r["net"]),
        net_without_best_day=min(0, r["net"]),
        drawdown=max(0, -r["net"]),
        hold=r["exit_s"] - r["entry_s"],
        annual=by_year,
        ci=interval(days, {DAY: round(r["net"] * 100)}),
    )


def freeze(root):
    files = {}
    for name in (
        "docs/m7-plan.md",
        "tools/m7_study.py",
        "quant/m7_account.py",
        "quant/m7_learn.py",
    ):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(name)
        files[name] = digest(root / name)
    (root / "fits").mkdir()
    for year in range(2021, 2027):
        cutoff = f"{year - 1}-10-01"
        latest = max(d for d in audit.DAYS if d < cutoff)
        view = dict(trees=[dict(discovery=["2020-01"])] * 48)
        forest = dict(trained_through=latest, n_train=year - 2020, absolute=view, approach=view)
        name = f"fits/{year}.json"
        dump(
            root / name, dict(year=year, cutoff=cutoff, latest=latest, n=year - 2020, trees=forest)
        )
        if year <= 2023:
            files["artifacts/model7/" + name] = digest(root / name)
    for name in ("selection.json", "docs/m7-selection.json"):
        dump(root / name, dict(winner="blend", passing_years=0, hashes=files))


class Package(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        freeze(self.root)
        warmup = [d for d in audit.CALENDAR if d.startswith("2022-10")][:20]
        write(
            self.root / "calibration.csv.gz",
            audit.CALIBRATION,
            [signal(amount=1) | dict(year=2023, date=d) for d in warmup],
        )
        self.signals = [signal(plan="reject"), signal(), signal(s=58903, amount=15)]
        self.ledger = [order(p, k) for p in audit.NAMES for k in audit.SCENARIOS]
        self.controls = [
            order("blend" if k == "long" else "linear", policy=k) for k in audit.CONTROLS
        ]
        days = []
        for d in audit.CALENDAR:
            try:
                audit.session(d)
                status = "eligible" if d == DAY else "no_signal"
            except ValueError:
                status = "roll"
            days.append(dict(date=d, status=status, offers=len(self.signals) if d == DAY else 0))
        periods, controls, matched = {}, {}, {}
        for period, (first, last) in audit.PERIODS.items():
            grid = [d for d in audit.CALENDAR if first <= d[:4] <= last]
            tables = periods[period] = {p: {} for p in audit.NAMES}
            for r in self.ledger:
                tables[r["policy"]][r["scenario"]] = stats(grid, r)
            controls[period] = {r["policy"]: stats(grid, r) for r in self.controls}
            matched[period] = {k: v["net"] for k, v in controls[period].items()}
        gates = dict(
            cadence=False,
            years=False,
            stress=False,
            drawdown=True,
            resolved=True,
            net_bound=False,
            control_bound=False,
            development=True,
            validation=False,
        )
        self.report = dict(
            days=days,
            periods=periods,
            winner="blend",
            controls=controls,
            matched=matched,
            control_ci=[0, 0],
            gates=gates,
        )

    def package(self):
        write(self.root / "offers.csv.gz", audit.OFFERS, self.signals)
        write(self.root / "ledger.csv.gz", [*audit.LEDGER, "trigger_s"], self.ledger)
        write(self.root / "controls.csv.gz", [*audit.LEDGER, "trigger_s"], self.controls)
        dump(self.root / "summary.json", self.report)
        dump(self.root / "sha256.json", {f: digest(self.root / f) for f in audit.FILES})
        with patch.object(audit, "ROOT", self.root):
            audit.verify(self.root)

    def test_independent_replay_and_rehashed_mutations(self):
        self.package()
        self.ledger[0]["reason"] = "stop"
        with self.assertRaisesRegex(ValueError, "different path"):
            self.package()
        self.ledger[0] = order(plan="reject")
        with self.assertRaisesRegex(ValueError, "selection"):
            self.package()
        self.ledger[0] = order()
        self.report["winner"] = "trees"
        with self.assertRaisesRegex(ValueError, "development choice"):
            self.package()

    def test_forecasts_and_intervals(self):
        self.signals[0]["linear"] += 1
        with self.assertRaisesRegex(ValueError, "blend arithmetic"):
            self.package()
        self.signals[0]["linear"] -= 1
        self.report["periods"]["development"]["blend"]["normal"]["ci"] = [12, 20]
        with self.assertRaisesRegex(ValueError, "interval"):
            self.package()

    def test_controls_freeze_and_verdict(self):
        self.report["control_ci"][0] = -0.01
        with self.assertRaisesRegex(ValueError, "paired interval"):
            self.package()
        self.report["control_ci"][0] = 0
        self.report["gates"]["cadence"] = True
        with self.assertRaisesRegex(ValueError, "gates"):
            self.package()
        (self.root / "quant/m7_account.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "m7_account.py"):
            self.package()
