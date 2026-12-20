"""Independent V17 calendar, paired diagnostics, prior-only fits and cash replay."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .m6_verify import check, read
from .m15_verify import manifest
from .m15_verify_archive import equal, limits, records
from .m16_verify import mean, paired
from .m16_verify_cash import accounts
from .m16_verify_inputs import CASES
from .m17_verify_extras import FILES as EXTRA_FILES
from .m17_verify_extras import extra
from .m17_verify_inputs import MODELS, inputs, models, sign

FILES = {
    "clock-audit.csv.gz",
    "clock.csv.gz",
    "breadth.csv.gz",
    "breadth.json",
    "fits.json",
    "learn.csv.gz",
    "paths.csv.gz",
    "paths.json",
    "paths-delay.json",
    "sign.json",
    "sign-refits.csv.gz",
    "portfolio.csv.gz",
    "accounts.json",
    "stats.json",
}
POLICIES = [*MODELS, "combined"]
PAIRS = ["breadth_vs_es", "es_vs_momentum", "combined_vs_all"]
CONTRASTS = ["breadth_vs_es", "es_vs_momentum", "breadth_vs_all"]


def forecast(r, policy):
    if policy == "combined":
        policy = "breadth" if r["cash"] else "all"
    return tuple(r[policy + "_" + k] for k in ("common", "direction", "side"))


def offers(rows, policy):
    for r in rows.values():
        c, d, side = forecast(r, policy)
        if side:
            yield r, side, c + abs(d), round(r["pts"] * 500)


def resolve(r, side, p, policy):
    name = "long" if side == 1 else "short"
    return tuple(r[f"{p}_{name}_{k}"] for k in ("exit_s", "exit", "reason", "trigger"))


def value(r, side, p, cost):
    if not side or r[p + "_entry"] is None:
        return 0
    gross = r[p + ("_long_gross" if side == 1 else "_short_gross")]
    return None if gross is None else gross - cost


def both(r, p):
    return r[p + "_long_gross"] is not None and r[p + "_short_gross"] is not None


def errors(report, a, names, p, start):
    y = [
        (
            (r[p + "_long_gross"] + r[p + "_short_gross"]) / 2,
            (r[p + "_long_gross"] - r[p + "_short_gross"]) / 2,
        )
        for r in a
    ]
    equal(report, "priced sample", n=len(a), zero=mean([x * x + z * z for x, z in y]))
    losses = {}
    for name in names:
        c = [(r[name + "_common"] - x) ** 2 for r, (x, _) in zip(a, y, strict=True)]
        d = [(r[name + "_direction"] - z) ** 2 for r, (_, z) in zip(a, y, strict=True)]
        total = [x + z for x, z in zip(c, d, strict=True)]
        losses[name] = {"": total, "_common": c, "_direction": d}
        equal(report, "dollar MSE", **{name: mean(total)})
    if len(names) == 1:
        return
    for key in CONTRASTS:
        left, right = key.split("_vs_")
        for field in losses[left]:
            change = [u - v for u, v in zip(losses[left][field], losses[right][field], strict=True)]
            paired(report, key + field, a, change, start, ci=key == "breadth_vs_es")


def approval(report, rows, name, p, cost):
    selected = [r for r in rows if r[name + "_side"]]
    known = [r for r in selected if value(r, r[name + "_side"], p, cost) is not None]
    net = [value(r, r[name + "_side"], p, cost) for r in known]

    def dependent(r):
        return abs(r[name + "_direction"]) <= 3.72 + 1e-12

    forecasted = [r[name + "_common"] + abs(r[name + "_direction"]) for r in known]
    equal(
        report,
        "approval",
        n=len(selected),
        known=len(known),
        requires_common=sum(map(dependent, selected)),
        long=sum(r[name + "_side"] > 0 for r in selected),
        unresolved=len(selected) - len(known),
        known_days=len({r["date"] for r in known}),
        net=mean(net),
        net_sum=sum(net),
        forecast=mean(forecasted),
        gross=mean([value(r, r[name + "_side"], p, 0) for r in known]),
    )
    paid = [r for r in known if both(r, p) and r[p + "_entry"] is not None]
    equal(
        report["attribution"],
        "side attribution",
        n=len(paid),
        predicted_common=mean([r[name + "_common"] for r in paid]),
        predicted_direction=mean([abs(r[name + "_direction"]) for r in paid]),
        common=mean([(r[p + "_long_gross"] + r[p + "_short_gross"]) / 2 for r in paid]),
        direction=mean(
            [r[name + "_side"] * (r[p + "_long_gross"] - r[p + "_short_gross"]) / 2 for r in paid]
        ),
    )
    sub = [value(r, r[name + "_side"], p, cost) for r in paid if dependent(r)]
    equal(report["dependent"], "approval depends on common", n=len(sub), net=mean(sub))

    def width(r):
        return {4: "minimum", 20: "maximum"}.get(r["pts"], "interior")

    for group in ("minimum", "interior", "maximum"):
        sub = [v for r, v in zip(known, net, strict=True) if width(r) == group]
        equal(
            report["widths"][group],
            "stop width",
            n=len(sub),
            net=mean(sub),
            clocks=sum(width(r) == group for r in rows),
            selected=sum(width(r) == group for r in selected),
        )


def compare(report, rows, key, p, cost, start):
    left, right = key.split("_vs_")
    groups = defaultdict(Counter)
    changed = set()
    dollars = []
    for r in rows:
        a, b = r[left + "_side"], r[right + "_side"]
        if a != b:
            changed.add(r["date"])
        group = (
            "idle"
            if not (a or b)
            else "same"
            if a == b
            else "removed"
            if not a
            else "added"
            if not b
            else "opposite"
        )
        x, y = value(r, a, p, cost), value(r, b, p, cost)
        dollars.append(x - y)
        groups[group].update(n=1, left_sum=x, right_sum=y, delta_sum=x - y)
    for label in ("same", "idle", "removed", "added", "opposite"):
        equal(
            report["groups"][label],
            "changed approvals",
            **{k: groups[label][k] for k in ("n", "left_sum", "right_sum", "delta_sum")},
        )
    equal(report, "paid change", n=len(dollars), changed_days=len(changed), delta_sum=sum(dollars))
    paired(report, "delta", rows, dollars, start, ci=key == "breadth_vs_es")


def controls(report, rows, p, cost):
    matched = [
        r
        for r in rows
        if value(r, 1, p, cost) is not None and value(r, sign(r["es_return"]), p, cost) is not None
    ]
    long = [value(r, 1, p, cost) for r in matched]
    momentum = [value(r, sign(r["es_return"]), p, cost) for r in matched]
    equal(report, "control clocks", clocks=len(rows))
    equal(
        report["paired"],
        "timed controls",
        n=len(matched),
        long_net=mean(long),
        momentum_net=mean(momentum),
        long_gross=mean([value(r, 1, p, 0) for r in matched]),
        momentum_gross=mean([value(r, sign(r["es_return"]), p, 0) for r in matched]),
        delta=mean(momentum) - mean(long),
    )


def delay(report, rows, name):
    total = Counter()
    for r in rows:
        _, _, side = forecast(r, name)
        if not side:
            continue
        total["approvals"] += 1
        n, z = value(r, side, "n", 3.72), value(r, side, "z", 6.22)
        if n is None or z is None:
            continue
        total.update(
            ordinary_gross=value(r, side, "n", 0),
            ordinary_net=n,
            stress_gross=value(r, side, "z", 0),
            stress_net=z,
            net_change=z - n,
            higher_fee=-2.5 * (r["z_entry"] is not None),
        )
        if r["n_entry"] is not None and r["z_entry"] is not None:
            old = resolve(r, side, "n", name)
            new = resolve(r, side, "z", name)
            total.update(
                paired_fills=1,
                entry_change=5 * side * (r["n_entry"] - r["z_entry"]),
                exit_change=5 * side * (new[1] - old[1]),
                changed_exit=int(new[0] != old[0]),
                changed_reason=int(new[2] != old[2]),
            )
    equal(
        report,
        "delay support",
        **{k: total[k] for k in ("approvals", "paired_fills", "changed_exit", "changed_reason")},
    )
    k = "ordinary_gross ordinary_net stress_gross stress_net entry_change exit_change net_change higher_fee".split()
    equal(
        report["totals"],
        "entry and exit attribution",
        **{x: total[x] for x in k},
        delay_gross=total["stress_gross"] - total["ordinary_gross"],
    )


def signs(folder, stats):
    summaries = read(folder / "sign.json")
    equal(summaries, "sign plan", draws=999, seed=17017)
    simulations = defaultdict(dict)
    for r in records(folder, "sign-refits"):
        pool = simulations[r["period"]]
        check(r["draw"] in range(1000) and r["draw"] not in pool, "sign draw")
        pool[r["draw"]] = r
    check(set(simulations) == {"all", "recent"}, "sign periods")
    for period, pool in simulations.items():
        report = summaries[period]
        initial = stats[period]["cash"]["normal"]
        check(len(pool) == 1000, "sign count")
        equal(
            pool[0],
            "sign observation",
            direction_mse_delta=initial["mse"]["breadth_vs_es_direction"],
            approved=initial["approvals"]["breadth"]["n"],
            net_delta=initial["comparison"]["breadth_vs_es"]["delta"],
        )
        for k in ("direction_mse_delta", "net_delta", "approved"):
            obs = pool[0][k]
            simulated = sorted(pool[i][k] for i in range(1, 1000))
            equal(
                report[k],
                "sign summary",
                observed=obs,
                median=median(simulated),
                interval=limits(simulated),
                le=sum(v <= obs for v in simulated),
                ge=sum(v >= obs for v in simulated),
            )


def statistics(folder, evaluation):
    reports = read(folder / "stats.json")
    paths = read(folder / "paths.json")
    delays = read(folder / "paths-delay.json")
    for doc in (reports, paths, delays):
        equal(doc, "sampling", seed=4017, draws=5000)
    for period, start in (("all", "2021"), ("recent", "2025")):
        rows = [r for r in evaluation.values() if r["date"] >= start]
        cash = [r for r in rows if r["cash"]]
        for name in ("breadth", "combined"):
            delay(delays[period][name], rows, name)
        for case, (p, _, fee) in CASES.items():
            cost = fee / 100
            for name, group in (("cash", cash), ("all_hours", rows)):
                report = reports[period][name][case]
                controls(paths[period][case]["cash" if name == "cash" else "all"], group, p, cost)
                known = [r for r in group if both(r, p)]
                paid = [r for r in known if r[p + "_entry"] is not None]
                equal(
                    report,
                    "sample",
                    n=len(group),
                    canceled=len(known) - len(paid),
                    incomplete=len(group) - len(known),
                )
                names = MODELS if name == "cash" else ["all"]
                errors(report["mse"], paid, names, p, start)
                for model in names:
                    approval(report["approvals"][model], group, model, p, cost)
                if name == "cash":
                    equal(report, "ETF fallback", fallback=sum(not r["c_ok"] for r in cash))
                    for key in CONTRASTS:
                        compare(report["comparison"][key], known, key, p, cost, start)
    signs(folder, reports)


def audit(folder):
    manifest(folder, FILES | EXTRA_FILES, all_files=True)
    rows, evaluation = inputs(folder)
    error = models(folder, rows, evaluation)
    books = accounts(folder, evaluation, POLICIES, PAIRS, offers, resolve)
    statistics(folder, evaluation)
    extra(folder, rows, evaluation, offers, resolve)
    print(
        f"V17 verified {len(rows):,} clocks, {len(evaluation):,} predictions, {len(books)} account "
        f"replays and paired results. Largest ridge residual {error:.3g}."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    audit(cli.parse_args().folder)
