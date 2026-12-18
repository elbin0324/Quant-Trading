"""Unrestricted Model 8 proposals, sized at the trigger under a common position budget."""

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from quant import m9_exit, m9_three
from tools import m8_risk as risk
from tools import m9_partial as partial
from tools.m9_bridge import load_context, paired_daily, usd

SIZES = {"one": 1, "two": 2, "three": 3, "variable": None}
PLANS = ("runners", "staged")
CAP = partial.CAP * 100
PROTOCOL = Path(__file__).resolve().parents[1] / "docs/m9-quantity.md"


def reserve(width, fee):
    if not 4 <= width <= 20 or width % risk.TICK or fee not in (372, 622):
        raise ValueError("Invalid width or cost")
    return round(width * risk.USD * 100) + fee


class Account:
    """Choose size before accessing the eventual entry or any leg exits. Cash is in cents."""

    def __init__(self, size):
        self.size = SIZES[size]
        self.day, self.cash = None, risk.START
        self.ready = self.daily = 0
        self.blocked = set()
        self.position_skips = self.session_skips = self.suspended_skips = 0
        self.orders = []

    def quantity(self, day, trigger, unit):
        if day != self.day:
            self.day, self.ready, self.daily = day, 0, 0
        if trigger < self.ready:
            return 0
        if self.cash < risk.FLOOR:
            self.suspended_skips += 1
            return 0
        budget = min(CAP, risk.SESSION + self.daily)
        n = self.size or min(3, budget // unit)
        if n < 1 or n * unit > budget:
            self.blocked.add(day)
            if unit * (self.size or 1) > CAP:
                self.position_skips += 1
            else:
                self.session_skips += 1
            return 0
        return n

    def accept(self, row, n, unit, result):
        if (
            row.date != self.day
            or not 1 <= n <= 3
            or (self.size is not None and self.size != n)
            or not self.ready <= row.trigger < result["exit_s"] <= 82800
            or round(100 * result["risk"]) != n * unit
            or n * unit > min(CAP, risk.SESSION + self.daily)
        ):
            raise ValueError("Paid exposure or clock differs from instruction")
        self.orders.append(
            dict(
                idx=row.Index,
                date=row.date,
                s=row.s,
                trigger=row.trigger,
                plan=row.plan,
                side=row.side,
                quantity=n,
                **result,
            )
        )
        reason = result["reason"]
        self.ready = 82800 if reason in ("gap", "cancel", "unresolved") else result["exit_s"]
        if reason not in ("cancel", "unresolved"):
            cents = round(result["net"] * 100)
            self.daily += cents
            self.cash += cents

    def summarize(self, dates, fee):
        if self.orders:
            rows = pd.DataFrame(self.orders).set_index("idx")
        else:
            # A fixed size may exceed the loss limit on every signal in a sample.
            columns = (
                "date entry_s entry side first_s exit_s first_reason last_reason last_net "
                "quantity reason gross net cost high low intra_drawdown risk"
            ).split()
            rows = pd.DataFrame(columns=columns, dtype=float).astype({"date": str})
        if rows.reason.eq("unresolved").any():
            raise ValueError("Unpriced position in quantity comparison")
        done = risk.fills(rows)
        contracts = int(done.quantity.sum())
        if (
            not rows.index.is_unique
            or round(done.net.sum() * 100) != self.cash - risk.START
            or round(done.cost.sum() * 100) != contracts * fee
        ):
            raise ValueError("Account did not reconcile")
        stats = partial.free_stats(rows, dates)
        stats.update(
            **partial.detail(rows),
            contracts=contracts,
            quantities={str(n): int(done.quantity.eq(n).sum()) for n in (1, 2, 3)},
            planned_risk=usd(done.risk.sum()),
            position_skips=self.position_skips,
            session_skips=self.session_skips,
            risk_skips=self.position_skips + self.session_skips,
            risk_skip_days=len(self.blocked),
            suspended=self.cash < risk.FLOOR,
            suspended_skips=self.suspended_skips,
            settlement_drawdown=m9_three.realized_drawdown(done),
        )
        if len(done):
            stats["worst_position"]["quantity"] = int(done.loc[done.net.idxmin(), "quantity"])
        stats["suspended_date"] = done.date.iloc[-1] if stats["suspended"] else None
        triple = done.loc[done.quantity == 3]
        if len(triple):
            stats["middle_leg"] = dict(
                net=usd(triple.second_net.sum()),
                exits=triple.second_reason.value_counts().to_dict(),
                three_fill_times=int(
                    ((triple.first_s < triple.second_s) & (triple.second_s < triple.exit_s)).sum()
                ),
            )
        return stats, done


def settle(t, p, row, paths, plan, n, fee):
    """Leave zero settlement amounts in unused slots for common drawdown arithmetic."""
    if plan not in PLANS or n not in (1, 2, 3):
        raise ValueError("Unknown size or structure")
    runner = paths["runner"]
    width = runner["stop_pts"]
    if n == 1:
        reason = runner["reason"]
        cost = 0 if reason in ("cancel", "unresolved") else fee / 100
        net = usd(runner["gross"] - cost) if reason != "unresolved" else None
        return dict(
            {f: runner[f] for f in risk.PATH_FIELDS},
            pts=width,
            risk=reserve(width, fee) / 100,
            cost=cost,
            net=net,
            first_s=runner["exit_s"],
            second_s=runner["exit_s"],
            first_reason=reason,
            last_reason=reason,
            first_net=0,
            second_net=0,
            last_net=net,
        )
    first = runner if plan == "runners" else paths["scalp"]
    if n == 2:
        out = partial.combine(t, p, row, first, runner, width, fee)
        return dict(out, second_s=out["first_s"], second_net=0)
    middle = runner if plan == "runners" else paths["stop"]
    return m9_three.combine(t, p, row, (first, middle, runner), fee)


def replay(pool, tape):
    if (
        not pool.index.is_unique
        or not pd.MultiIndex.from_frame(pool[["date", "trigger"]]).is_monotonic_increasing
    ):
        raise ValueError("Unordered offers")
    books = {
        scenario: {(plan, size): Account(size) for plan in PLANS for size in SIZES}
        for scenario in risk.SCENARIOS
    }
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples():
            k = t.searchsorted(row.trigger, side="right")
            width = m9_exit.plans(t[:k], p[:k], row)["runner"]["stop_pts"]
            for scenario, (delay, fee) in risk.SCENARIOS.items():
                unit = reserve(width, fee)
                requests = [
                    (plan, book, book.quantity(day, row.trigger, unit))
                    for (plan, _), book in books[scenario].items()
                ]
                if not any(n for _, _, n in requests):
                    continue
                paths = m9_exit.replay(t, p, row, delay)
                if any(paths[m]["stop_pts"] != width for m in ("scalp", "stop", "runner")):
                    raise ValueError("Initial stop changed after submission")
                prices = {}
                for plan, book, n in requests:
                    if not n:
                        continue
                    if (plan, n) not in prices:
                        prices[plan, n] = settle(t, p, row, paths, plan, n, fee)
                    book.accept(row, n, unit, prices[plan, n])
    return books


def difference(current, reference, dates):
    """Compare common positions and account changes without assuming unavailable sizes fit."""
    paired = paired_daily(current, reference, dates)
    same = current.index.intersection(reference.index)
    if any(
        not current.loc[same, name].eq(reference.loc[same, name]).all()
        for name in ("entry_s", "entry", "side")
    ):
        raise ValueError("Changed common fill")
    added = current.index.difference(reference.index)
    lost = reference.index.difference(current.index)
    paired.update(
        common=len(same),
        common_change=usd(current.loc[same].net.sum() - reference.loc[same].net.sum()),
        added=len(added),
        added_net=usd(current.loc[added].net.sum()),
        lost=len(lost),
        lost_net=usd(reference.loc[lost].net.sum()),
    )
    if usd(paired["common_change"] + paired["added_net"] - paired["lost_net"]) != paired["change"]:
        raise ValueError("Entry attribution mismatch")
    return paired


def summarize(books, dates, fee, control):
    report, records = {}, {}
    for plan in PLANS:
        parts = report[plan] = {}
        for size in SIZES:
            stats, rows = books[plan, size].summarize(dates, fee)
            parts[size], records[plan, size] = stats, rows
        for size, stats in parts.items():
            for other in ("one", "two"):
                stats[f"vs_{other}"] = difference(records[plan, size], records[plan, other], dates)
            if plan == "staged":
                stats["vs_runners"] = difference(
                    records[plan, size], records["runners", size], dates
                )
        expected = control["runners" if plan == "runners" else "split"]
        for field in (
            "n active gross cost net risk_skips suspended counts annual risk_overruns "
            "session_breaches settlement_drawdown marked_drawdown partial"
        ).split():
            if parts["two"][field] != expected[field]:
                raise ValueError(f"Two-contract replay differs on {field}")
    if not records["runners", "one"].equals(records["staged", "one"]):
        raise ValueError("One runner changed")
    return report


def study(folder, private, tape, control):
    text = PROTOCOL.read_text().partition("\n## Replay results")[0].rstrip()
    offers, _, _, digests = risk.sources(folder, current=True)
    pool = partial.free_signals(offers, load_context(private))
    previous = json.loads(control.read_bytes())
    if (
        not previous["unrestricted"]
        or previous["sources"] != digests
        or previous["passing"] != len(pool)
    ):
        raise ValueError("Incompatible historical reference")
    periods = {}
    for stage, years in risk.STAGES.items():
        dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
        books = replay(pool[pool.date.isin(dates)], tape)
        periods[stage] = {
            name: summarize(books[name], dates, fee, previous["periods"][stage][name])
            for name, (_, fee) in risk.SCENARIOS.items()
        }
    total = {}
    for scenario in risk.SCENARIOS:
        total[scenario] = {}
        for plan in PLANS:
            part = total[scenario][plan] = {}
            for size in SIZES:
                cells = [v[scenario][plan][size] for v in periods.values()]
                part[size] = {
                    k: round(sum(c[k] for c in cells), 2)
                    for k in ("net", "gross", "cost", "n", "contracts", "risk_skips", "suspended")
                }
    return dict(
        protocol_sha256=hashlib.sha256(text.encode()).hexdigest(),
        sources=digests,
        unrestricted=True,
        passing=len(pool),
        position_cap=CAP / 100,
        session_limit=risk.SESSION / 100,
        floor=risk.FLOOR / 100,
        start=risk.START / 100,
        periods=periods,
        separate_starts=total,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model8", type=Path, default=Path("artifacts/model8"))
    cli.add_argument("--private", type=Path, default=Path("artifacts/m8_private"))
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--control", type=Path, default=Path("artifacts/model9/partial-open.json"))
    cli.add_argument("--output", type=Path, default=Path("artifacts/model9/quantity.json"))
    args = cli.parse_args()
    result = study(args.model8, args.private, args.tape, args.control)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
