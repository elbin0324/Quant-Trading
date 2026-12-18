"""Independent Model 9 audit on synthetic observations and rehashed changes."""

import gzip
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from quant import m9_verify as audit
from quant.m6_verify import digest
from tests.test_m6_verify import dump
from tests.test_m6c_verify import write
from tests.test_m7_verify import DAY, stats

GAINS = {
    (2023, method, "rejection"): 0.05 if method in ("runner", "scalp") else 0
    for method in audit.EXITS[1:]
}


def offer(day=DAY, p=0.625):
    r = dict(
        date=day,
        s=57603,
        trigger=57624,
        window=1,
        plan="sweep",
        sweep=True,
        parent_plan="",
        parent_submitted=False,
        parent_trigger=0,
        family="rejection",
        side=1,
        d=-1,
        atr=1,
        z_pts=6,
        struct_pts=4,
        struct_capped=0,
        anchor=4999.5,
        quality="aligned",
        level="prior_cash_low",
        lo=4999.75,
        hi=5000.25,
        price=5000,
        mark=5000,
        trigger_mark=5001,
    )
    for name in audit.MODELS:
        switch = name in ("runner", "scalp")
        q = 0.625 if name == "simple" else p + 0.125 * switch
        ev = (2 * q - 1) * 30
        score = ev - 6 if switch else ev
        values = q, 30, 30, ev, 1.5 if switch else 0, score
        r.update(zip((k + "_" + name for k in audit.FIELDS), values, strict=True))
    return r | dict(joint=r["score_runner"], rule=r["ev_quick"], choice="runner")


class Forecast(unittest.TestCase):
    def test_tied_exit_and_simultaneous_bound(self):
        row = offer()
        audit.forecast(row, 2023, GAINS)
        for change in (
            dict(choice="scalp"),
            dict(gain_runner=1.6),
            dict(p_quick=1),
            dict(loss_stop=29),
            dict(score_runner=15),
            dict(rule=9),
            dict(joint=7.5),
            dict(gain_simple=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.forecast(row | change, 2023, GAINS)

    def test_setup_and_confirmed_failure(self):
        first = offer() | dict(
            plan="break",
            family="break",
            sweep=False,
            side=-1,
            anchor=5000.25,
            trigger_mark=4999,
        )
        second = offer() | dict(
            plan="reject",
            family="fail_break",
            sweep=False,
            trigger=57650,
            parent_plan="break",
            parent_trigger=57624,
            parent_submitted=True,
        )
        contacts, marks = {}, {}
        audit.signal(first, contacts, marks)
        audit.signal(second, contacts, marks)
        for change in (
            dict(side=-1),
            dict(trigger=57626),
            dict(parent_trigger=57625),
            dict(parent_submitted=False),
            dict(family="rejection"),
            dict(anchor=5000),
            dict(struct_pts=5.5),
            dict(struct_capped=1),
            dict(window=0),
        ):
            contacts, marks = {}, {}
            audit.signal(first, contacts, marks)
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.signal(second | change, contacts, marks)
        with self.assertRaisesRegex(ValueError, "family"):
            audit.signal(second, {}, {})

    def test_prior_quarter_and_strict_limits(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(audit, "YEARS", range(2021, 2022)),
        ):
            root = Path(directory)
            history = sorted(d for d in audit.DAYS if d.startswith("2020-10"))[:20]
            cal = [offer(d) | dict(year=2021) for d in history]
            row = offer("2021-01-04", p=0.75)
            row.update({k + "_limit": (9 if k == "joint" else 7.5) - 3.72 for k in audit.SCREENS})
            model = {k: {"constant": value} for k, value in (("p", 0.625), ("loss", 1), ("win", 1))}
            simple = {2021: (dict(mean=[0] * 13, scale=[1] * 13), model)}
            frozen = {}

            def publish(name, fields, rows):
                path = root / f"{name}.csv.gz"
                write(path, fields, rows)
                frozen[name] = sha256(gzip.decompress(path.read_bytes())).hexdigest()

            def read_pool():
                gains = {(2021, k, f): v for (_, k, f), v in GAINS.items()}
                return audit.candidates(root, frozen, {}, gains, {}, simple)

            publish("calibration", audit.CALIBRATION, cal)
            publish("offers", audit.OFFERS, [row])
            pool = read_pool()
            self.assertEqual([len(pool[k][row["date"]]) for k in audit.SCREENS], [1, 1, 0, 1])
            write(root / "offers.csv.gz", audit.OFFERS, [row | dict(joint_limit=10)])
            with self.assertRaisesRegex(ValueError, "frozen development"):
                read_pool()
            publish("offers", audit.OFFERS, [row | dict(joint_limit=10)])
            with self.assertRaisesRegex(ValueError, "threshold"):
                read_pool()
            publish("offers", audit.OFFERS, [row | dict(p_simple=0.5)])
            with self.assertRaisesRegex(ValueError, "simple fit"):
                read_pool()
            publish("offers", audit.OFFERS, [row])
            publish("calibration", audit.CALIBRATION, cal[1:])
            with self.assertRaisesRegex(ValueError, "insufficient"):
                read_pool()


def candidate(s=57603):
    r = offer()
    r.update(s=s, trigger=s + 21, window=int(s + 21 >= 55800) + int(s + 21 >= 66600))
    r.update(
        first=0, first_limit=0, outputs=tuple(r[p + k] for k in audit.MODELS for p in ("ev_", "p_"))
    )
    for k in audit.SCREENS:
        r[k] = (9 if k == "joint" else 7.5) - 3.72
        r[k + "_limit"] = 0
    return r


def order(r, policy="joint", scenario="normal"):
    risk_method = (
        policy[4:]
        if policy.startswith("fix_")
        else {"joint": "runner", "switch": "runner", "rule": "quick"}.get(policy, "base")
    )
    stop = 6 if risk_method in ("base", "uncap") else 4
    target = {"base": 6, "stop": 6, "scalp": 3, "quick": 3}.get(risk_method)
    fee = 622 if scenario in ("fees", "both") else 372
    delay = 12 if scenario in ("delay", "both") else 6
    gross = -3000
    start = r["trigger"] + delay
    score = (
        0
        if policy == "first"
        else (9 if policy == "joint" or policy.startswith("fix_") else 7.5) - 3.72
    )
    return {k: r[k] for k in audit.MATCH} | dict(
        policy=policy,
        scenario=scenario,
        method=risk_method,
        score=score,
        threshold=0,
        risk=(500 * stop + fee) / 100,
        stop_pts=stop,
        target_pts=target,
        max_minutes=10 if risk_method == "quick" else 90,
        entry_s=start,
        entry=5000,
        exit_s=start + 100 + delay // 2,
        exit=4994,
        stop=5000 - stop,
        target=5000 + target if target else None,
        barrier_s=start + 100,
        reason="stop",
        gross=gross / 100,
        low=-30,
        high=2.5,
        intra_drawdown=32.5,
        cost=fee / 100,
        net=(gross - fee) / 100,
        balance=(3_000_000 + gross - fee) / 100,
    )


def replay(offers, rows, policy="joint", scenario="normal", shared=None):
    pool = {k: {DAY: offers} for k in (*audit.SCREENS, "first")}
    audit.replay([DAY], pool, rows, policy, scenario, shared or ({}, {}, {}))


class Execution(unittest.TestCase):
    def test_all_screens_and_forced_exits_share_entry(self):
        row = candidate()
        shared = {}, {}, {}
        for name in audit.POLICIES:
            for scenario in audit.SCENARIOS if name == "joint" else audit.PAIRED:
                replay([row], [order(row, name, scenario)], name, scenario, shared)
        other = order(row, "joint", "fees") | dict(high=1.25, intra_drawdown=31.25)
        with self.assertRaisesRegex(ValueError, "inconsistent path"):
            replay([row], [other], "joint", "fees", shared)

    def test_cash_delays_risk_and_priority(self):
        r = candidate()
        original = order(r)
        for change in (
            dict(net=-30),
            dict(balance=30000),
            dict(cost=6.22),
            dict(risk=33.72),
            dict(stop_pts=6),
            dict(target_pts=6),
            dict(entry_s=57629),
            dict(exit_s=57732),
            dict(reason="target"),
            dict(reason="trail"),
            dict(barrier_s=None),
            dict(stop=4995),
            dict(low=-20),
            dict(intra_drawdown=31),
            dict(method="base"),
            dict(score=11),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay([r], [original | change])
        with self.assertRaisesRegex(ValueError, "missing order"):
            replay([r], [])
        with self.assertRaisesRegex(ValueError, "extra order"):
            replay([r], [original, original])

    def test_stall_trail_and_timeout(self):
        r = candidate()
        stall = order(r, "fix_stall")
        at = stall["entry_s"] + 600
        stall.update(reason="stall", barrier_s=at, exit_s=at + 3)
        replay([r], [stall], "fix_stall")
        with self.assertRaisesRegex(ValueError, "priority"):
            replay([r], [stall | dict(barrier_s=at - 1)], "fix_stall")
        trail = order(r, "fix_trail") | dict(reason="trail", high=20, intra_drawdown=50)
        replay([r], [trail], "fix_trail")
        timed = order(r, "rule") | dict(reason="time", barrier_s=at - 2, exit_s=at)
        replay([r], [timed], "rule")
        with self.assertRaisesRegex(ValueError, "priority"):
            replay([r], [timed | dict(barrier_s=at - 3)], "rule")

    def test_ready_uses_contact_and_daily_budget(self):
        a = candidate(66500)
        first = order(a)
        fresh = first["exit_s"] + 300
        b, c = candidate(fresh - 1), candidate(fresh)
        last = order(c)
        last["balance"] = 29932.56
        replay([a, b, c], [first, last])
        with self.assertRaisesRegex(ValueError, "selected offer"):
            replay([a, b, c], [first, order(b)])
        bad = first | dict(
            gross=-280, exit=4944, low=-280, intra_drawdown=282.5, net=-283.72, balance=29716.28
        )
        replay([a, b, c], [bad])
        replay([a, b, c], [first | dict(reason="gap")])

    def test_exit_risk_and_marked_drawdown(self):
        days = [DAY, "2023-01-04", "2023-01-05"]
        a = candidate()
        r = order(a)
        replay([a], [r])
        out = stats(days, r)
        brief = dict(
            n=1, net=-33.72, predicted=11.28, gross_hit=0, p=0.75, stops=1, targets=0, hit=0
        )
        out.update(
            worst_day_date=DAY,
            worst_trade=-33.72,
            worst_trade_date=DAY,
            unresolved_dates=[],
            risk_overruns=1,
            cap_breaches=0,
            session_breaches=0,
            planned_risk=23.72,
            net_per_risk=-33.72 / 23.72,
            net_over_drawdown=-1,
            best_two=dict.fromkeys(days[1:], 0),
            net_without_best_two=-33.72,
            net_without_m7_dates=-33.72,
            marked_drawdown=33.72,
            marked_session_breaches=0,
            worst_marked_day=-33.72,
            groups=dict(rejection=brief),
            all=brief,
            methods=dict(runner=1),
            reasons=dict(stop=1),
            by_window={"1": brief},
        )
        audit.account(days, [r], out, "joint")
        with self.assertRaisesRegex(ValueError, "marked_drawdown"):
            audit.account(days, [r], out | dict(marked_drawdown=32.5), "joint")

    def test_cancelled_and_unresolved_block_session(self):
        a, b = candidate(), candidate(70002)
        unresolved = order(a) | dict(
            reason="unresolved",
            exit_s=82800,
            exit=None,
            barrier_s=None,
            gross=None,
            net=None,
            low=None,
            high=None,
            intra_drawdown=None,
            cost=0,
            balance=30000,
        )
        cancelled = unresolved | dict(
            reason="cancel",
            entry_s=None,
            entry=None,
            stop=None,
            gross=0,
            net=0,
        )
        for first in (unresolved, cancelled):
            replay([a, b], [first])
            with self.assertRaisesRegex(ValueError, "extra order"):
                replay([a, b], [first, order(b)])
            with self.assertRaises(ValueError):
                replay([a, b], [first | dict(cost=3.72)])


class Release(unittest.TestCase):
    def test_source_freeze_and_rehashed_fit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in audit.FILES | audit.SOURCES:
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text(name)
            sources = {name: digest(root / name) for name in audit.SOURCES}
            for year in (2021, 2022, 2023):
                name = f"fits/{year}.json"
                sources["artifacts/model9/" + name] = digest(root / name)
            freeze = dict(
                primary="joint", hashes=sources, development=dict.fromkeys(audit.TABLES, "x")
            )
            dump(root / "freeze.json", freeze)
            dump(root / "docs/m9-freeze.json", freeze)

            def verify():
                dump(root / "sha256.json", {name: digest(root / name) for name in audit.FILES})
                with patch.object(audit, "ROOT", root):
                    audit.manifest(root)

            verify()
            (root / "fits/2023.json").write_text("tamper")
            with self.assertRaisesRegex(ValueError, "frozen fit"):
                verify()
            (root / "quant/m9_account.py").write_text("changed")
            with self.assertRaisesRegex(ValueError, "m9_account"):
                verify()

    def test_future_training_sample(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fits").mkdir()
            dump(
                root / "fits/2021.json",
                dict(n=1, year=2021, latest="2020-10-01", cutoff="2020-10-01"),
            )
            with self.assertRaisesRegex(ValueError, "annual fit"):
                audit.fits(root)

    def test_gates_require_strictly_positive_lower_bounds(self):
        sample = dict(
            net=1,
            net_without_best_two=0,
            unresolved=0,
            drawdown=3000,
            annual={"2023": dict(frequency=1, coverage=0.8, net=1)},
        )
        periods = {k: dict(joint=dict(normal=sample, both=sample)) for k in audit.PERIODS}
        report = dict(
            periods=periods,
            gates=dict(
                cadence=True,
                resolved=True,
                development=True,
                validation=True,
                years=True,
                stress=True,
                drawdown=False,
                concentration=False,
                net_bound=True,
                base_bound=False,
                first_bound=True,
            ),
        )
        bounds = dict(joint=0.01, first=0.02, base=0)
        audit.gates(report, bounds)
        report["gates"]["base_bound"] = True
        with self.assertRaisesRegex(ValueError, "gates"):
            audit.gates(report, bounds)
