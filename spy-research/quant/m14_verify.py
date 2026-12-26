"""Offline scalar replay of the public Model 14 evidence, using Python 3.11+.

Reconstruct all three annual fits, forecasts, one-MES submissions and cash flows
from the published observations. These checks cannot establish the original
feed, recover omitted signals or authenticate the supplied manifest.
"""

import argparse
import csv
from collections import Counter, defaultdict
from itertools import groupby
from math import ceil, cos, fsum, isclose, log2, pi, sin, sqrt
from pathlib import Path

from .m6_verify import DAYS, START, check, file_hash, read, same, session
from .m6c_verify import CALENDAR
from .m12_verify import (
    BOUNDS,
    ENTRY,
    EXIT,
    ID,
    LEDGER,
    PATH,
    SCENARIOS,
    SIDE,
    YEARS,
    account,
    rows,
)
from .m13_verify import (
    ALTERNATIVES,
    LOCK,
    OPEN,
    RECENT,
    SETUP,
    activity,
    daily,
    key,
    paths,
    signal,
    verdict,
)

FILES = {
    "summary.json",
    "seed.csv.gz",
    "v13-ledger.csv.gz",
    "seconds.csv.gz",
    "fits.json",
    "offers.csv.gz",
    "ledger.csv.gz",
    "daily.csv.gz",
}
POLICIES = ("model", "market", "clock", "rule", "inverse", "shadow")
SCORES = {"market": "market_r", "clock": "clock_r", "reference": "v13_signed_r"}
FEE = 3.72
RIDGE = 1600
CLOCK = "const f_sin f_cos f_sin2 f_cos2".split()
MARKET = (
    CLOCK
    + """
f_short_day f_prior_return f_location f_gap f_night f_open_night f_cash f_twap
f_breadth f_hour f_volatility
""".split()
)
EVENTS = """
f_attack f_rule f_outside f_acceptance f_retest f_sweep f_volume f_efficiency f_body
""".split()
TERMS = MARKET + EVENTS
SPEC = (
    ("", TERMS, "signed_r", "best_side"),
    ("market_", MARKET, "market_r", "market_side"),
    ("clock_", CLOCK, "clock_r", "clock_side"),
)
REFERENCE = ["v13_signed_r", "v13_best", "v13_side"]
FORECAST = """
signed_r best_side market_r market_side clock_r clock_side p_long p_short edge_r score v14_side
""".split()
SEED = [*ID, "pts", "n_long_net", "n_short_net", *TERMS[1:]]
OFFERS = [
    *ID,
    *SETUP,
    *FORECAST,
    *TERMS[1:],
    "x_volume_ok",
    "x_volume_surge",
    "x_volume_pressure",
    "g_eff",
    "e_runway",
    *(p + k for p, _, _ in SCENARIOS.values() for k in (*PATH, *ALTERNATIVES)),
]


def near(a, b):
    return isclose(a, b, rel_tol=0, abs_tol=1e-11)


def features(r, limit):
    """Recompute clock and signed level effects that have published inputs."""
    t = r["trigger"]
    angle = 2 * pi * t / 86400
    expected = {
        "f_sin": sin(angle),
        "f_cos": cos(angle),
        "f_sin2": sin(2 * angle),
        "f_cos2": cos(2 * angle),
        "f_short_day": max(0, 1 - (limit - 30 - t) / 7200),
        "f_open_night": r["f_night"] if 55800 <= t < 59400 else 0,
    }
    check(all(abs(r[k]) <= 4 for k in TERMS[1:]), "scaled feature bounds")
    # Inverting log2 can round a true integer tick count slightly upward.
    # One average range step equals 1/72 point, far above roundoff.
    ticks = ceil(32 * 2 ** r["f_volatility"] - 1e-10)
    check(
        -1 <= r["f_volatility"] <= 2 and r["pts"] == min(80, max(32, ticks)) / 4,
        "volatility scale or stop distance",
    )
    if r["s"] is None:
        check(all(r[k] == 0 for k in EVENTS), "nonzero event terms on grid")
    else:
        rule = r["f_rule"]
        check(
            r["f_attack"] == r["d"]
            and rule in (-1, 1)
            and r["f_outside"] in (0, rule)
            and 0 <= rule * r["f_acceptance"] <= sqrt(10)
            and r["f_retest"] == rule * (r["stage"] == 2)
            and r["f_sweep"] in (0, rule)
            and 0 <= rule * r["f_efficiency"] <= 3,
            "event orientation",
        )
    if "mark" in r:
        d, rule = r["d"], r["rule"]
        check(
            r["x_volume_ok"] in (0, 1) and near(1 - r["e_runway"], expected["f_short_day"]),
            "volume availability or horizon",
        )
        expected.update(
            f_volatility=max(-2, min(2, log2(r["current_atr"]))),
            f_rule=rule,
            f_sweep=rule * r["e_sweep"],
            f_volume=rule * r["x_volume_surge"] if r["x_volume_ok"] else 0,
            f_efficiency=3 * rule * abs(r["g_eff"]),
            f_body=3 * d * r["x_volume_pressure"] if r["x_volume_ok"] else 0,
        )
    for k, v in expected.items():
        check(near(r[k], v), f"derived feature {k}")


def forecast(r, fit):
    """Verify all three scalar products and the strict after-cost approval."""
    for prefix, terms, score, side in SPEC:
        beta = fit[prefix + "coef"]
        predicted = beta[0] + fsum(r[k] * b for k, b in zip(terms[1:], beta[1:], strict=True))
        check(
            near(predicted, r[score]) and r[side] == (1 if r[score] >= 0 else -1),
            f"score or side {score}",
        )
    value = r["signed_r"] * (5 * r["pts"])
    check(
        near(r["p_long"], value - FEE)
        and near(r["p_short"], -value - FEE)
        and r["v14_side"] == direction(r, "model")
        and r["edge_r"] == abs(r["signed_r"])
        and near(r["score"], (abs(value) - FEE) / (5 * r["pts"]))
        and (max(r["p_long"], r["p_short"]) > 1e-12) == bool(r["v14_side"]),
        "dollar forecast or economic gate",
    )


def direction(r, policy):
    """The economic gate always uses normal costs, including in stressed accounts."""
    if policy == "reference":
        return r["v13_side"]
    score = r[SCORES.get(policy, "signed_r")]
    if abs(score) * (5 * r["pts"]) - FEE <= 1e-12:
        return 0
    if policy in ("rule", "inverse"):
        return r["rule"] * (1 if policy == "rule" else -1)
    return 1 if score > 0 else -1


def order(r, policy="model"):
    score = r[SCORES.get(policy, "signed_r")]
    return r["trigger"], -abs(score), r["s"], r["d"], r["stage"]


def _submission(r, side, policy, scenario):
    prefix, _, fee = SCENARIOS[scenario]
    path = prefix + SIDE[side]
    return dict(
        policy="model" if policy == "reference" else policy,
        scenario=scenario,
        side=side,
        risk=(round(500 * r["pts"]) + fee) / 100,
        cost=0 if r[path + "reason"] in OPEN else fee / 100,
        pts=r["pts"],
        **{k: r[k] for k in ID},
        **{k: r[prefix + k] for k in ENTRY},
        **{k: r[path + k] for k in (*EXIT, *BOUNDS)},
    )


def dispatch(batch, balances, orders, routing):
    """Commit by the policy's own ranking. Recognize exits only once their clock arrives."""
    for book, ledger in orders.items():
        policy, scenario = book
        _, _, fee = SCENARIOS[scenario]
        opening = cash = balances[book]
        outstanding = None
        locked = False
        for r in sorted(batch, key=lambda row: order(row, policy)):
            side = direction(r, policy)
            if not side:
                continue
            counts = routing[policy, scenario, r["date"]]
            if outstanding:
                if r["trigger"] < outstanding["exit_s"]:
                    counts["occupied"] += 1
                    continue
                locked = outstanding["reason"] in LOCK
                cash += round(100 * (outstanding["net"] or 0))
                outstanding = None
            risk = round(500 * r["pts"]) + fee
            if locked:
                counts["halt"] += 1
            elif policy != "shadow" and cash - risk < 2_000_000:
                counts["floor"] += 1
            elif policy != "shadow" and risk > min(12_000, 30_000 + cash - opening):
                counts["loss_budget"] += 1
            else:
                counts["sent"] += 1
                outstanding = _submission(r, side, policy, scenario)
                ledger.append(outstanding)
        if outstanding:
            cash += round(100 * (outstanding["net"] or 0))
        balances[book] = cash


def accounts(root, report, orders, *, reference=False):
    """Match every submitted order and each book's whole, recent and annual results."""
    stats = {"reference": report["v13"]} if reference else report["accounts"]
    policies = {"reference"} if reference else set(POLICIES)
    check(
        stats.keys() == policies and all(a.keys() == SCENARIOS.keys() for a in stats.values()),
        "account coverage",
    )
    ledger = rows(root, "v13-ledger" if reference else "ledger", LEDGER)
    for (p, s), expected in orders.items():
        label = f"{p} {s}"
        for submit in expected:
            actual = next(ledger, None)
            check(actual is not None, f"missing {label} order")
            for k, v in submit.items():
                check(actual[k] == v, f"{label} {submit['date']} {submit['trigger']} {k}")
        a = stats[p][s]
        account(a, expected, label)
        recent = [r for r in expected if r["date"].startswith(RECENT)]
        account(a["recent"], recent, label + " recent", year=RECENT)
        counts = Counter(r["date"] for r in expected if r["reason"] not in OPEN)
        for period, record in [("", a), (RECENT, a["recent"]), *a["annual"].items()]:
            days = [d for d in CALENDAR if d.startswith(period)]
            check(record["activity"] == activity(counts, days), f"activity {label} {period}")
    check(next(ledger, None) is None, "surplus ledger rows")
    if not reference:
        check(report["verdict"] == verdict(stats["model"]), "overall verdict")


def ridge(gram, rhs, size):
    """Solve the positive-definite leading block and compute the trace of its hat matrix."""
    a = []
    for i in range(size):
        row = gram[i][:size]
        row[i] += RIDGE
        a.append(row + [rhs[i]] + [int(i == j) for j in range(size)])
    for i in range(size):
        pivot = a[i][i]
        check(pivot > 0, "positive ridge pivot")
        a[i] = [v / pivot for v in a[i]]
        for j in range(size):
            if i != j:
                b = a[j][i]
                a[j] = [x - b * y for x, y in zip(a[j], a[i], strict=True)]
    trace = fsum(row[size + 1 + i] for i, row in enumerate(a))
    return [row[size] for row in a], size - RIDGE * trace


class History:
    """Cumulative normal equations. A completed session can only affect a later year."""

    def __init__(self):
        self.days = []
        self.total = Counter()
        self.sources = {"grid": Counter(), "events": Counter()}
        self.gram = [[0.0] * len(TERMS) for _ in TERMS]
        self.rhs = [0.0] * len(TERMS)
        self.yy = 0.0

    def add(self, day, batch):
        """Count unresolved pairs separately. Share a slot's mass across both sources."""
        groups = defaultdict(list)
        support = defaultdict(set)
        for r in batch:
            name = "grid" if r["s"] is None else "events"
            counts = self.sources[name]
            counts["input_n"] += 1
            a, b = r["n_long_net"], r["n_short_net"]
            if a is None or b is None:
                counts["unresolved"] += 1
                continue
            counts["n"] += 1
            counts["ties"] += a == b
            slot = int(r["trigger"]) // 1800
            support[name].add(slot)
            y = (a - b) / (10 * r["pts"])
            groups[slot].append((r, name, y))
        if groups:
            check(not self.days or day > self.days[-1], "training order")
            self.days.append(day)
        for name, slots in support.items():
            self.sources[name]["days"] += 1
            self.sources[name]["slots"] += len(slots)
        self.total["slots"] += len(groups)
        for block in groups.values():
            weight = 1 / (4 * len(block))
            for r, name, y in block:
                self.sources[name]["weight"] += weight
                self.yy += weight * y**2
                x = [1.0, *(r[k] for k in TERMS[1:])]
                for i, z in enumerate(x):
                    if z:
                        wx = weight * z
                        self.rhs[i] += wx * y
                        line = self.gram[i]
                        for j in range(i + 1):
                            line[j] += wx * x[j]

    def audit(self, year, fit):
        check(
            self.days
            and self.days[-1] < year
            and fit["first"] == self.days[0]
            and fit["latest"] == self.days[-1]
            and fit["year"] == int(year)
            and fit["cutoff"] == f"{year}-01-01"
            and fit["penalty"] == RIDGE
            and fit["slot_seconds"] == 1800
            and fit["horizon_seconds"] == 7200,
            f"training chronology and specification {year}",
        )
        totals = dict(
            slots=self.total["slots"],
            days=len(self.days),
            months=len({d[:7] for d in self.days}),
            weight=self.total["slots"] / 4,
        )
        check(fit["sources"].keys() == self.sources.keys(), "training sources")
        for field in ("input_n", "n", "ties", "unresolved"):
            totals[field] = sum(v[field] for v in self.sources.values())
        for name, c in self.sources.items():
            reported = fit["sources"][name]
            for k in ("input_n", "n", "ties", "unresolved", "days", "slots", "weight"):
                check(same(c[k], reported[k]), f"training {year} {name} {k}")
        for k, v in totals.items():
            check(same(v, fit[k]), f"training {year} {k}")

        gram = [
            [self.gram[max(i, j)][min(i, j)] for j in range(len(TERMS))] for i in range(len(TERMS))
        ]
        check(
            all(
                same(x, y)
                for line, ref in zip(gram, fit["xtwx"], strict=True)
                for x, y in zip(line, ref, strict=True)
            )
            and all(same(x, y) for x, y in zip(self.rhs, fit["xtwy"], strict=True))
            and same(self.yy, fit["ytwy"]),
            f"weighted moments {year}",
        )
        independent = {}
        for prefix, terms, score, _ in SPEC:
            beta, df = ridge(gram, self.rhs, len(terms))
            check(
                fit[prefix + "features"] == terms
                and all(near(x, y) for x, y in zip(beta, fit[prefix + "coef"], strict=True))
                and near(df, fit[prefix + "effective_df"]),
                f"ridge fit {year} {score}",
            )
            independent[prefix + "coef"] = beta
        return independent


def seed(day, batch):
    """Half-hour samples through 2025 plus the 2020 reaction sample."""
    limit = session(day)
    check(day < "2026", "seed year")
    names = [(r["trigger"] // 1800,) if r["s"] is None else key(r) for r in batch]
    check(len(set(names)) == len(batch), "duplicate seed")
    for r in batch:
        t, s, pts = r["trigger"], r["s"], r["pts"]
        check(
            t % 1 == 0 and 1200 <= t <= limit - 1845 and 8 <= pts <= 20 and pts % 0.25 == 0,
            "training trigger or stop",
        )
        if s is None:
            check(
                r["d"] is r["stage"] is None and t % 1800 <= 10,
                "training grid identity",
            )
        else:
            check(
                day.startswith("2020")
                and 1200 <= s <= t
                and s % 1 == 0
                and r["d"] in SIDE
                and r["stage"] in (1, 2),
                "seed reaction identity",
            )
        a, b = r["n_long_net"], r["n_short_net"]
        check((a == 0) == (b == 0), "unpaired cancellation")
        for v in a, b:
            check(
                v in (None, 0) or v == (round((v + FEE) / 1.25) * 125 - 372) / 100,
                "training net amount",
            )
        features(r, limit)


def batches(stream):
    """Require calendar order, with an empty batch supplied for each silent day."""
    groups = groupby(stream, lambda r: r["date"])
    stamp, items = next(groups, (None, None))
    for day in sorted(DAYS):
        batch = []
        if stamp == day:
            batch = list(items)
            stamp, items = next(groups, (None, None))
        yield day, batch
    check(stamp is None, "unscheduled or disordered record")


def common_clocks(batch):
    """Same-trigger grid and event rows must agree on market inputs and labels."""
    seen = {}
    for r in batch:
        values = tuple(r[k] for k in (*MARKET[1:], "pts", "n_long_net", "n_short_net"))
        check(seen.setdefault(r["trigger"], values) == values, "same-clock disagreement")


def availability(r):
    expected = "aligned" if r["date"] < "2026-08-01" else "unverified"
    check(r["quality"] == expected, "minute coverage")
    terms = dict(
        prior=("f_prior_return", "f_location", "f_outside"),
        gap=("f_gap",),
        night=("f_night",),
        cash=("f_cash",),
        breadth=("f_breadth",),
        hour=("f_hour",),
    )
    for name, columns in terms.items():
        value = r["has_" + name]
        check(
            value in ("True", "False") and (value == "True" or all(r[k] == 0 for k in columns)),
            f"missing context {name}",
        )
    check(
        (r["has_gap"] == "False" or r["has_prior"] == "True")
        and (r["has_breadth"] == "False" or r["has_hour"] == "True")
        and (r["trigger"] >= 55800 or r["has_cash"] == "False")
        and (r["trigger"] >= 3660 or r["has_hour"] == "False"),
        "context chronology",
    )


def decisions(day, batch, fits, *, secondary=False):
    year = day[:4]
    check(
        year in YEARS
        and len({key(r) for r in batch}) == len(batch)
        and batch == sorted(batch, key=order),
        f"duplicate or unsorted decisions {day}",
    )
    limit, parents = session(day), {}
    for r in batch:
        signal(r, parents, limit)
        availability(r)
        features(r, limit)
        forecast(r, fits[year])
        if not secondary:
            v = r["v13_signed_r"]
            best = r["d"] if v == 0 else 1 if v > 0 else -1
            check(r["v13_best"] == best and r["v13_side"] in (0, best), "reference direction")
    paths(day, batch)


def verify(folder):
    root = Path(folder)
    manifest = root / "sha256.json"
    check(manifest.is_file() and not manifest.is_symlink(), "manifest path")
    hashes = read(manifest)
    check(FILES <= hashes.keys() and manifest.name not in hashes, "manifest inventory")
    for name, expected in hashes.items():
        check(file_hash(root, name) == expected, name)
    report = read(root / "summary.json")
    fits = read(root / "fits.json")
    check(report["days"] == CALENDAR and fits.keys() == set(YEARS), "calendar and fit coverage")
    orders = {(p, s): [] for p in POLICIES for s in SCENARIOS}
    baseline = {("reference", s): [] for s in SCENARIOS}
    balances = dict.fromkeys(orders | baseline, START)
    routing = defaultdict(Counter)
    history = History()
    offers, scored, extras = Counter(), Counter(), Counter()
    reconstructed = {}
    training = batches(rows(root, "seed", SEED))
    evaluation = batches(rows(root, "offers", [*OFFERS, *REFERENCE]))
    secondary = batches(rows(root, "seconds", OFFERS))
    previous = None
    for (day, past), (d, batch), (s, extra) in zip(training, evaluation, secondary, strict=True):
        check(day == d == s, "calendar alignment")
        year = day[:4]
        if year != previous and year in YEARS:
            reconstructed[year] = history.audit(year, fits[year])
        previous = year
        if past:
            seed(day, past)
        if extra:
            decisions(day, extra, reconstructed, secondary=True)
            common_clocks(extra)
            extras[year] += len(extra)
        if batch:
            decisions(day, batch, reconstructed)
            dispatch(batch, balances, baseline, defaultdict(Counter))
            offers[day] = len(batch)
            scored[year] += len(batch)
            dispatch(batch, balances, orders, routing)
        common_clocks(past + batch)
        if year < "2026":
            history.add(day, past + batch)
    for y, fit in fits.items():
        check(
            fit["main_scored"] == scored[y]
            and fit["extra_scored"] == extras[y]
            and fit["scored"] == scored[y] + extras[y],
            f"forecast count {y}",
        )
    check(
        fits["2021"]["sources"]["events"]["input_n"] == report["coverage"]["2020"]["eligible"]
        and sum(extras.values()) == report["coverage"]["seconds"]["eligible"],
        "input coverage",
    )
    daily(root, report, offers, orders, routing)
    accounts(root, report, orders)
    accounts(root, report, baseline, reference=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model14"))
    args = cli.parse_args()
    try:
        result = verify(args.folder)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        EOFError,
        csv.Error,
        ArithmeticError,
    ) as exc:
        cli.error(str(exc))
    n = sum(result["coverage"][y]["eligible"] for y in YEARS)
    print(f"Verified 18 annual regressions, {n:,} decisions and 12 continuous one-MES accounts.")
    extra = result["coverage"]["seconds"]["eligible"]
    print(f"Verified {extra:,} secondary decisions and both V13 reference ledgers.")
    unresolved = sum(a["unresolved"] for p in result["accounts"].values() for a in p.values())
    if unresolved:
        print(f"{unresolved} simulated orders lack an exit price. Later balances are provisional.")
    print("Private price history, omitted signals and actual fills cannot be verified here.")
