"""Verify the V16 release from its published files and four V15 files, Python only."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import fmean

from .m6_verify import check, read
from .m15_verify import manifest
from .m15_verify_archive import equal, limits, resample
from .m16_verify_cash import accounts, vetoed
from .m16_verify_inputs import CASES, FEATURES, PEERS, inputs, key, models

FILES = {
    "accounts.json",
    "portfolio.csv.gz",
    "stats.json",
    "paths.csv.gz",
    "paths.json",
    "structure.csv.gz",
    "context.csv.gz",
    "context-audit.csv.gz",
    "context.json",
    "learn.csv.gz",
    "fits.json",
}
PRIOR = {"timing.csv.gz", "learn.csv.gz", "accounts.json"}
PERIODS = {"all": "2021", "recent": "2025", "no_volume": "2026-08"}


def mean(values):
    return fmean(values) if values else None


def paired(report, label, rows, values, start, *, ci=True):
    """Recalculate a ratio estimate on a common support and its calendar-month interval."""
    expected = {label: mean(values)}
    if rows and ci:
        totals = Counter()
        counts = Counter()
        for r, v in zip(rows, values, strict=True):
            month = r["date"][:7]
            totals[month] += v
            counts[month] += 1
        expected[label + "_ci"] = limits(resample(totals, counts, start))
    equal(report, "matched mean", **expected)


def compare_errors(report, rows, losses, start):
    equal(report, "error", n=len(rows), **{k: mean(v) for k, v in losses.items()})
    for a, b in (
        ("full", "geometry"),
        ("full", "structure"),
        ("structure", "geometry"),
        ("full", "zero"),
    ):
        if b in losses:
            delta = [x - y for x, y in zip(losses[a], losses[b], strict=True)]
            paired(report, a + "_vs_" + b, rows, delta, start, ci=start == "2021")


def rejection(report, rows, start):
    for name, group in (("all", rows), ("approved", [r for r in rows if r["v15_side"]])):
        a = [r for r in group if r["q_result"] != "unknown"]
        y = [r["q_result"] == "reject" for r in a]
        out = report[name]
        equal(
            out,
            "rejection",
            unknown=len(group) - len(a),
            rate=mean(y),
            expiries=sum(r["q_result"] == "expiry" for r in a),
        )
        losses = {
            k: [(r[k + "_reject"] - v) ** 2 for r, v in zip(a, y, strict=True)] for k in FEATURES
        }
        compare_errors(out, a, losses, start)


def gross(r, p, path, follow=True):
    if path == "early":
        x = r[p + "_gross"]
        return x if x is None or follow else -x
    name = "follow" if follow else "fade"
    return r[f"{path}_{p}_{name}_gross"]


def veto(report, rows, p, cost, start):
    proposed = [r for r in rows if r["v15_side"]]
    known = [r for r in proposed if gross(r, p, "early") is not None]
    net = [gross(r, p, "early") - cost * (r[p + "_entry"] is not None) for r in known]
    effects = [-v if vetoed(r) else 0 for r, v in zip(known, net, strict=True)]
    skipped = sum(map(vetoed, proposed))
    equal(
        report,
        "veto",
        n=len(proposed),
        known=len(known),
        vetoed=skipped,
        kept=len(proposed) - skipped,
        baseline=mean(net),
        retained=mean([x + y for x, y in zip(net, effects, strict=True)]),
        avoided_losses=sum(max(0, v) for v in effects),
        foregone_gains=-sum(min(0, v) for v in effects),
        delta_sum=sum(effects),
    )
    paired(report, "delta", known, effects, start)
    for name, skip in (("keep", False), ("skip", True)):
        selected = report[name]["by_outcome"]
        for result in ("reject", "expiry", "break", "unknown"):
            group = [r for r in proposed if vetoed(r) == skip and r["q_result"] == result]
            amount = sum(
                gross(r, p, "early") - cost
                for r in group
                if gross(r, p, "early") is not None and r[p + "_entry"] is not None
            )
            equal(selected[result], "veto attribution", n=len(group), net_sum=amount)


def economics(report, rows, path, p, cost, start):
    priced = [
        r for r in rows if gross(r, p, path) is not None and gross(r, p, path, False) is not None
    ]
    a = [r for r in priced if r[p + "_entry"] is not None]
    equal(report, "outcomes", canceled=len(priced) - len(a), incomplete=len(rows) - len(priced))
    y = [(gross(r, p, path), gross(r, p, path, False)) for r in a]
    errors = {"zero": [(f * f + g * g) / 2 for f, g in y]}
    if path == "early":
        for name, k in (("v15_hit", "v15_gross"), ("v15_direct", "direct_gross")):
            errors[name] = [(r[k] - f) ** 2 for r, (f, _) in zip(a, y, strict=True)]
    for model in FEATURES:
        label = path + "_" + model + "_"
        direction, common, side = (label + k for k in ("direction", "common", "side"))
        errors[model] = [
            ((r[common] + r[direction] - f) ** 2 + (r[common] - r[direction] - g) ** 2) / 2
            for r, (f, g) in zip(a, y, strict=True)
        ]
        proposed = [r for r in rows if r[side]]
        pairs = [(r, gross(r, p, path, r[side] == r["d"])) for r in proposed]
        valid = [(r, v) for r, v in pairs if v is not None]
        equal(
            report["approvals"][model],
            "proposals",
            n=len(pairs),
            known=len(valid),
            unresolved=len(pairs) - len(valid),
            days=len({r["date"] for r in proposed}),
            buy=sum(r[side] > 0 for r in proposed),
            follow=sum(r[side] == r["d"] for r in proposed),
            gross=mean([v for _, v in valid]),
            forecast=mean([r[common] + abs(r[direction]) for r, _ in valid]),
            net=mean([v - cost * (r[p + "_entry"] is not None) for r, v in valid]),
        )
    compare_errors(report["mse"], a, errors, start)


def path_check(report, rows, p, cost, fills, start):
    modes = ("early", "bridge", "wide")
    for label in ("follow", "fade", "approvals", "fills"):
        out = report[label]
        group = [
            r
            for r in rows
            if label in ("follow", "fade")
            or (r["v15_side"] if label == "approvals" else key(r) in fills)
        ]
        equal(out, "path visits", visits=len(group))
        follow = label != "fade"
        a = [r for r in group if all(gross(r, p, m, follow) is not None for m in modes)]
        equal(out["paired"], "matched exits", n=len(a))
        fees = [cost * (r[p + "_entry"] is not None) for r in a]
        values = {}
        sign = 1 if follow else -1
        risk = [5 * (r["b"] + sign * r["d"] * (r["visit"] - r["level"])) for r in a]
        for m in modes:
            pr = [gross(r, p, m, follow) for r in a]
            values[m] = [v - c for v, c in zip(pr, fees, strict=True)]
            over = [max(0, -x - v) for x, v in zip(risk, pr, strict=True)]
            equal(
                out["totals"][m],
                "path cash",
                net=sum(values[m]),
                gross=sum(pr),
                cost=sum(fees),
                over=sum(v > 0 for v in over),
                over_dollars=sum(over),
            )
            equal(out["paired"], "net per exit", **{m + "_net": mean(values[m])})
        for name, left, right in (
            ("time", "bridge", "early"),
            ("target", "wide", "bridge"),
            ("total", "wide", "early"),
        ):
            changes = [x - y for x, y in zip(values[left], values[right], strict=True)]
            paired(
                out["paired"],
                name + "_delta",
                a,
                changes,
                start,
                ci=label in ("approvals", "fills"),
            )


def stats(folder, evaluation, books):
    outcomes, paths = read(folder / "stats.json"), read(folder / "paths.json")
    for report in (outcomes, paths):
        equal(report, "resampling plan", seed=4017, draws=5000)
    for period, start in PERIODS.items():
        rows = [r for r in evaluation.values() if r["date"] >= start]
        q = outcomes[period]
        equal(q, "study visits", n=len(rows))
        rejection(q["rejection"], rows, start)
        for case, (p, _, cents) in CASES.items():
            cost = cents / 100
            veto(q["veto"][case], rows, p, cost, start)
            for path in ("early", "wide"):
                economics(q[path][case], rows, path, p, cost, start)
            fills = {key(r) for r in books["v15", case] if r["net"] is not None}
            path_period = "post_volume" if period == "no_volume" else period
            path_check(paths[case][path_period], rows, p, cost, fills, start)


def context(folder, rows):
    info = read(folder / "context.json")
    check(info["features"] == PEERS, "context terms")
    count = Counter(r["date"] for r in rows.values())
    check(
        sum(info["prefix_dates"].values()) == info["checked"]
        and all(n == count[day] for day, n in info["prefix_dates"].items()),
        "reported prefix counts",
    )
    for name, data in info["samples"].items():
        if name == "v15_hit":
            a = [r for r in rows.values() if r.get("v15_side")]
        elif name.isdigit():
            a = [r for r in rows.values() if r["date"].startswith(name)]
        else:
            start = "2026-08" if name == "late_2026" else PERIODS[name]
            a = [r for r in rows.values() if r["date"] >= start]
        equal(
            data,
            "context coverage",
            visits=len(a),
            dates=len({r["date"] for r in a}),
            cash=sum(55800 <= r["s"] < 79200 for r in a),
            peers_5m=sum({"c_nq_5m", "c_rty_5m"} <= r["available"] for r in a),
            available={k: sum(k in r["available"] for r in a) for k in PEERS},
        )


def audit(folder):
    prior = folder.parent / "model15"
    manifest(folder, FILES, all_files=True)
    manifest(prior, PRIOR, all_files=False)
    rows, evaluation = inputs(folder, prior)
    context(folder, rows)
    error = models(folder, rows, evaluation)
    books = accounts(folder, evaluation)
    stats(folder, evaluation, books)
    print(
        f"V16 verified {len(rows):,} visits, {len(evaluation):,} predictions, {len(books)} "
        f"account replays and paired results. Largest leaf discrepancy {error:.3g}."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    audit(cli.parse_args().folder)
