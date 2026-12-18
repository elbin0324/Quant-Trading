"""Verify Model 5 public artifacts with the matching source checkout and standard library.

The supplied hashes check integrity relative to a manifest. They do not authenticate it.
Private observations, panels and forecasts are absent. Stress simulations, model fits,
signal selection from all alternatives and resampling intervals cannot be replayed here.
"""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from itertools import groupby
from math import isclose, isfinite
from pathlib import Path
from statistics import median

SOURCE = Path(__file__).resolve().parent
MODULES = """m2_sim m3_engine m3_levels m3_replay m4_context m4_market m4_touch m4_account
m4_learner m5_account m5_events m5_exits m5_market m5_panel m5_quality m5_structure
m5_train m5_study""".split()
HALVES = [f"{y}-{m}-01" for y in range(2020, 2027) for m in ("01", "07")][1:]
FITS = {f"{folder}/{q}.json" for folder in ("fits", "revised") for q in HALVES}
REQUIRED = FITS | {
    "development.csv",
    "validation.json",
    "selection.json",
    "final.csv",
    "final.json",
    "accuracy.json",
    "coverage.json",
    "report.html",
    "density.json",
    "fixed.json",
    "ablation.json",
    "seconds.json",
    "pilot.csv",
    "pilot.json",
}
LEARNERS = ("structure", "market", "trees")
CANDIDATES = ("stack", *LEARNERS, "uncalibrated", "revision")
POLICIES = (*CANDIDATES, "active", "follow", "fade")
STRESS = ("normal", "fees", "delay", "both")
NUMBERS = """s detector price lo hi mark minutes pts structure market trees side risk D C
entry_s entry exit_s exit stop stop_trigger_s gross cost net balance""".split()
OPTIONAL = {"D", "C", "entry_s", "entry", "exit", "stop", "stop_trigger_s", "gross", "net"}
START, FEE = 30000, 3.72

# Weekdays omitted by the study's joint CMES/XNYS full-session calendar.
EXCLUDED = {
    2020: "0101 0120 0217 0410 0525 0703 0907 1126 1127 1224 1225",
    2021: "0101 0118 0215 0402 0531 0705 0906 1125 1126 1224",
    2022: "0117 0221 0415 0530 0620 0704 0905 1124 1125 1226",
    2023: "0102 0116 0220 0407 0529 0619 0703 0704 0904 1123 1124 1225",
    2024: "0101 0115 0219 0329 0527 0619 0703 0704 0902 1128 1129 1224 1225",
    2025: "0101 0109 0120 0217 0418 0526 0619 0703 0704 0901 1127 1128 1224 1225",
    2026: "0101 0119 0216 0403 0525 0619 0703 0907 1126 1127",
}


def calendar():
    days = set()
    d = date(2020, 1, 1)
    while d <= date(2026, 12, 11):
        if d.weekday() < 5 and d.strftime("%m%d") not in EXCLUDED[d.year].split():
            days.add(d.isoformat())
        d += timedelta(days=1)
    return days


DAYS = calendar()
SESSIONS = Counter(d[:4] for d in DAYS)


def check(ok, label):
    if not ok:
        raise ValueError(f"Verification failed at {label}")


def same(x, y):
    if x is None or y is None:
        return x is y
    return isclose(x, y, rel_tol=0, abs_tol=1e-7)


def read(path):
    def unique(entries):
        obj = dict(entries)
        check(len(obj) == len(entries), f"duplicate field in {path.name}")
        return obj

    def number(value):
        x = float(value)
        check(isfinite(x), f"nonfinite value in {path.name}")
        return x

    return json.loads(
        path.read_bytes(), object_pairs_hook=unique, parse_float=number, parse_constant=number
    )


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(root):
    path = root / "sha256.json"
    check(not path.is_symlink() and not (root / "fits").is_symlink(), "manifest path")
    hashes = read(path)
    check(isinstance(hashes, dict) and REQUIRED <= hashes.keys(), "manifest coverage")
    for name, expected in hashes.items():
        rel = Path(name)
        check(
            name
            and rel.as_posix() == name
            and not rel.is_absolute()
            and ".." not in rel.parts
            and "\\" not in name
            and name != "sha256.json",
            "unsafe manifest path",
        )
        file = root
        for part in rel.parts:
            file = file / part
            check(not file.is_symlink(), name)
        check(file.is_file() and digest(file) == expected, name)
    for folder in ("fits", "revised"):
        check(
            {p.name for p in (root / folder).glob("*.json")} == {Path(f).name for f in FITS},
            "fit files",
        )
    return hashes


def frozen(root, hashes, record):
    docs = SOURCE.parent / "docs"
    check(
        (root / "selection.json").read_bytes() == (docs / "m5-selection.json").read_bytes(),
        "selection mirror",
    )
    check(record["through"] == "2024-12-31", "decision cutoff")
    files = [SOURCE / f"{k}.py" for k in MODULES] + [docs / "m5-plan.md"]
    files.extend([SOURCE / "m5_revision.py", docs / "m5-revision.md"])
    check(record["source"] == {p.name: digest(p) for p in files}, "frozen source")
    for folder in ("fits", "revised"):
        first = {q + ".json": hashes[f"{folder}/{q}.json"] for q in HALVES if q < "2025"}
        check(record[folder] == first, f"development {folder}")
    for name in ("development.csv", "validation.json"):
        check(record["development"][name] == hashes[name], name)
    private = {
        f"{year}-{kind}.parquet" for year in range(2020, 2025) for kind in ("events", "grid")
    }
    check(set(record["panels"]) == private, "private panel inventory")
    for value in [*record["panels"].values(), record["development"]["predictions-2024.parquet"]]:
        check(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "private hash format")


def models(root, folder="fits"):
    """Check fit boundaries and return the prior-fold calibration for each half-year."""
    previous, counts, params = "2020-01-01", Counter(), {}
    for q in HALVES:
        model = read(root / folder / f"{q}.json")
        check(model["asof"] == q, f"asof {q}")
        check(model["structure"]["version"] == "m5-structure-1", f"level version {q}")
        check(model["market"]["version"] == "mes-market-5", f"market version {q}")
        for key in LEARNERS:
            part = model[key]
            last, n = part["trained_through"], part["n_train"]
            check(
                last in DAYS and previous <= last < q and type(n) is int and n > counts[key],
                f"{key} training {q}",
            )
            counts[key] = n
        check(
            counts["structure"] == counts["trees"]
            and model["structure"]["trained_through"] == model["trees"]["trained_through"],
            f"event samples {q}",
        )
        cols = model["trees"]["features"]
        check(
            cols[:2] == ["minutes", "pts"] and all(k.startswith("x_") for k in cols[2:]),
            f"tree inputs {q}",
        )
        cal = model["calibration"]
        if q == HALVES[0]:
            check(cal is None, "first calibration")
            initial = counts["trees"]
        else:
            check(
                cal["through"] in DAYS
                and previous <= cal["through"] < q
                and cal["prior"] == counts["trees"] - initial,
                f"calibration history {q}",
            )
            for field in ("beta", "single"):
                coef = cal[field]
                check(len(coef) == 3 and all(0 <= x <= 1 for x in coef), f"{field} {q}")
            check(sum(cal["beta"]) <= 1 + 1e-12 and cal["cutoff"] >= 0, f"calibration weights {q}")
            common = model["structure"]["common"]
            check(
                set(common) == {"10", "30"}
                and all(isfinite(x) and x <= 0 for x in common.values()),
                f"common allowance {q}",
            )
            params[q] = dict(**cal, common=common)
        previous = q
    return params


def forecast(r, params):
    name, d, c = r["policy"], r["D"], r["C"]
    if name in ("follow", "fade"):
        check(d is c is None and r["minutes"] == 10, "mechanical policy")
        check(r["side"] == r["detector"] * (1 if name == "follow" else -1), "mechanical side")
        return
    check(d is not None and c is not None and c <= 0 and d * r["side"] > 0, "forecast direction")
    q = r["date"][:4] + ("-01-01" if r["date"][5:7] < "07" else "-07-01")
    cal = params[q]
    values = [r[k] for k in LEARNERS]
    minimum = FEE
    if name in LEARNERS:
        expected = r[name] * cal["single"][LEARNERS.index(name)]
    elif name in ("stack", "revision"):
        expected = sum(x * b for x, b in zip(values, cal["beta"]))
    elif name in ("active", "uncalibrated"):
        expected = sum(values) / 3
        minimum = cal["cutoff"] if name == "active" else 6.22
    else:
        raise ValueError("Unknown policy")
    if name in ("market", "trees", "active"):
        check(c == 0, "directional estimate")
    else:
        check(same(c, cal["common"][str(int(r["minutes"]))]), "common estimate")
    check(same(d, expected) and abs(d) + c > minimum, "forecast threshold or weights")


def attempt(r):
    day = date.fromisoformat(r["date"])
    friday = 15 + (4 - day.replace(day=1).weekday()) % 7
    check(r["date"] in DAYS and not (day.month % 3 == 0 and 2 <= friday - day.day <= 8), "calendar")
    s, finish, side = r["s"], r["exit_s"], r["side"]
    limit = 82800
    if r["date"] < "2021-06-28" and s < 81000:
        limit = 80100
    minutes, pts = r["minutes"], r["pts"]
    check(
        s >= 1200 and s % 60 >= 2 and s % 1 == finish % 1 == 0 and s < finish <= limit,
        "session timing",
    )
    check(minutes in (10, 30) and limit - s >= minutes * 60 + 45, "holding window")
    check(side in (-1, 1) and r["detector"] in (-1, 1), "market side")
    check(
        r["family"] in ("reject", "break", "retest") and r["quality"] in ("aligned", "unverified"),
        "signal",
    )
    for field in ("mark", "lo", "hi", "price", "entry", "stop", "exit"):
        v = r[field]
        check(v is None or (v > 0 and v % 0.25 == 0), field)
    check(
        r["lo"] <= r["price"] <= r["hi"]
        and (r["mark"] > r["hi"] if r["detector"] == 1 else r["mark"] < r["lo"]),
        "reaction geometry",
    )
    check(
        (3 if minutes == 10 else 5) <= pts <= 20
        and pts % 0.25 == 0
        and r["risk"] == round(5 * pts + FEE, 2),
        "planned risk",
    )
    reason, trigger = r["reason"], r["stop_trigger_s"]
    if reason == "cancel":
        check(
            r["entry_s"] is r["entry"] is r["stop"] is trigger is r["exit"] is None, "cancellation"
        )
        check(r["net"] == r["cost"] == r["gross"] == 0, "cancel cash")
        return
    start = r["entry_s"]
    check(
        start is not None and start % 1 == 0 and s + 6 <= start <= s + 15 and start < finish,
        "entry delay",
    )
    check(r["entry"] is not None and r["stop"] == r["entry"] - side * pts, "fill-anchored stop")
    due = start + 60 * minutes
    if trigger is not None:
        check(trigger % 1 == 0 and start < trigger < min(finish, due), "stop trigger")
    if reason == "unresolved":
        check(
            finish == limit and r["exit"] is r["gross"] is r["net"] is None and r["cost"] == 0,
            "unresolved",
        )
        return
    check(reason in ("time", "stop", "gap") and finish < limit and r["exit"] is not None, "exit")
    if reason == "stop":
        check(
            trigger is not None and trigger + 3 <= due and trigger + 3 <= finish <= trigger + 12,
            "stop delay",
        )
    if reason == "time":
        check(due <= finish <= due + 9 and (trigger is None or trigger + 3 > due), "time exit")
    gross = side * 5 * (r["exit"] - r["entry"])
    check(r["gross"] == gross and r["cost"] == FEE and r["net"] == round(gross - FEE, 2), "cash")


def account(rows):
    balance, previous = START, ""
    for day, group in groupby(rows, lambda r: r["date"]):
        check(day > previous, "session order")
        previous = day
        fills = daily = released = 0
        locked = False
        for n, r in enumerate(group, 1):
            check(
                not locked
                and n <= 5
                and fills < 3
                and r["s"] >= released
                and balance >= 20_000
                and daily > -300
                and 0 < r["risk"] <= min(120, round(300 + daily, 2)),
                f"budget {day}",
            )
            attempt(r)
            locked = r["reason"] in ("gap", "unresolved")
            released = r["exit_s"] + 1
            if r["reason"] not in ("cancel", "unresolved"):
                fills += 1
                released = r["exit_s"] + 300
                daily = round(daily + r["net"], 2)
                balance = round(balance + r["net"], 2)
            check(r["balance"] == balance, f"balance {day}")


def totals(rows, reported, label):
    daily = Counter()
    gross = net = wins = peak = drawdown = 0
    holds = []
    for r in rows:
        if r["reason"] in ("cancel", "unresolved"):
            continue
        gross += r["gross"]
        net += r["net"]
        peak = max(peak, net)
        drawdown = max(drawdown, peak - net)
        daily[r["date"]] += r["net"]
        wins += r["net"] > 0
        holds.append(r["exit_s"] - r["entry_s"])
    n, sessions = len(holds), reported["sessions"]
    days = list(daily.values())
    if len(days) < sessions:
        days.append(0)
    computed = dict(
        n=n,
        attempts=len(rows),
        active=len(daily),
        unresolved=sum(r["reason"] == "unresolved" for r in rows),
        gaps=sum(r["reason"] == "gap" for r in rows),
        gross=gross,
        cost=n * FEE,
        net=net,
        ending=START + net,
        drawdown=drawdown,
        per_day=net / sessions,
        hit=wins / n if n else None,
        hold=median(holds) if n else None,
        frequency=n / sessions,
        per_fill=net / n if n else None,
        worst_day=min(days),
        net_without_best_day=net - max(days),
    )
    for k, v in computed.items():
        check(same(reported[k], v), f"{label} {k}")


def reports(table, years):
    check(set(table) == set(POLICIES), "policy coverage")
    for name, runs in table.items():
        check(set(runs) == {*years, *STRESS}, f"scenario coverage {name}")
        for key, a in runs.items():
            fee = 6.22 if key in ("fees", "both") else FEE
            sessions = SESSIONS[key] if key in years else sum(SESSIONS[y] for y in years)
            n = a["n"]
            check(
                a["sessions"] == sessions and type(n) is int and 0 <= n <= 3 * sessions,
                f"{name} calendar",
            )
            check(
                0 <= a["unresolved"] <= sessions
                and n + a["unresolved"] <= a["attempts"] <= 5 * sessions,
                "attempt count",
            )
            check(
                len(a["ci"]) == 2 and a["ci"][0] <= a["ci"][1] and a["drawdown"] >= 0,
                "risk estimates",
            )
            check(
                same(a["cost"], n * fee)
                and same(a["gross"] - a["cost"], a["net"])
                and same(a["ending"], START + a["net"])
                and same(a["per_day"], a["net"] / sessions),
                f"scenario cash {name} {key}",
            )
        for field in ("attempts", "n", "unresolved", "gaps", "gross", "cost", "net"):
            check(
                same(sum(runs[y][field] for y in years), runs["normal"][field]), f"annual {field}"
            )


def ledger(path, table, years, fits):
    reports(table, years)
    groups = {name: [] for name in POLICIES}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {*NUMBERS, "date", "policy", "reason", "quality", "level", "family"}
        check(
            reader.fieldnames
            and required <= set(reader.fieldnames)
            and len(reader.fieldnames) == len(set(reader.fieldnames)),
            "ledger schema",
        )
        for r in reader:
            name = r["policy"]
            check(name in groups and r["date"][:4] in years and r["level"], "ledger role or dates")
            for field in NUMBERS:
                v = float(r[field]) if r[field] else None
                check(field in OPTIONAL if v is None else isfinite(v), field)
                r[field] = v
            forecast(r, fits["revised" if name == "revision" else "fits"])
            groups[name].append(r)
    for name, rows in groups.items():
        account(rows)
        totals(rows, table[name]["normal"], f"{path.name} {name}")
        for y in years:
            totals([r for r in rows if r["date"].startswith(y)], table[name][y], f"{name} {y}")
    return groups


def selection(record, validation):
    dev, val, whole = (validation[k] for k in ("development", "validation", "all"))
    eligible = {}
    for name in CANDIDATES:
        a, b = dev[name]["normal"], val[name]["normal"]
        if (
            a["net"] > 0
            and b["net"] > 0
            and a["n"] >= 150
            and b["n"] >= 50
            and whole[name]["both"]["net"] > 0
            and all(run[name][k]["unresolved"] == 0 for run in (dev, val, whole) for k in STRESS)
        ):
            eligible[name] = whole[name]["normal"]["ci"][0]
    chosen = max(eligible, key=eligible.get) if eligible else "stack"
    check(
        record["eligible"] == eligible
        and record["chosen"] == chosen
        and record["qualified"] is bool(eligible),
        "qualification",
    )


def verdict(record, final):
    check(
        final["chosen"] == record["chosen"] and final["qualified"] is record["qualified"],
        "chosen policy",
    )
    runs = final["table"][record["chosen"]]
    a, baseline = runs["normal"], final["m4"]["normal"]
    delta = final["delta"]
    check(baseline["net"] == 612.45 and baseline["sessions"] == a["sessions"], "Model 4 reference")
    check(
        same(delta["net"], a["net"] - baseline["net"])
        and same(delta["per_day"], delta["net"] / a["sessions"])
        and len(delta["ci"]) == 2
        and delta["ci"][0] <= delta["ci"][1],
        "paired comparison",
    )
    gates = dict(
        sample=a["n"] >= 100,
        consistent=min(runs["2025"]["net"], runs["2026"]["net"]) > 0,
        stress=all(runs[z]["net"] > 0 for z in ("fees", "delay", "both")),
        interval=a["ci"][0] > 0,
        drawdown=a["drawdown"] < 3000,
        resolved=all(runs[z]["unresolved"] == 0 for z in STRESS),
        beats_m4=a["net"] > baseline["net"],
    )
    check(final["hurdles"] == gates, "final hurdles")
    check(final["passed"] is (record["qualified"] and all(gates.values())), "final verdict")
    return a


def verify(folder):
    root = Path(folder)
    hashes = manifest(root)
    record = read(root / "selection.json")
    frozen(root, hashes, record)
    fits = {name: models(root, name) for name in ("fits", "revised")}
    validation = read(root / "validation.json")
    reports(validation["development"], ("2021", "2022", "2023"))
    reports(validation["validation"], ("2024",))
    dev = ledger(
        root / "development.csv", validation["all"], ("2021", "2022", "2023", "2024"), fits
    )
    for name, rows in dev.items():
        earlier = [r for r in rows if r["date"] < "2024"]
        totals(earlier, validation["development"][name]["normal"], f"development {name}")
        # Validation starts fresh. A binding account floor can change its actions.
        later = rows[len(earlier) :]
        if (
            all(r["balance"] >= 20000 for r in rows)
            and START + validation["all"][name]["2024"]["worst_day"] >= 20000
        ):
            running = START
            for r in later:
                running += r["net"] or 0
                if running < 20000:
                    break
            else:
                totals(later, validation["validation"][name]["normal"], f"validation {name}")
    selection(record, validation)
    final = read(root / "final.json")
    ledger(root / "final.csv", final["table"], ("2025", "2026"), fits)
    return verdict(record, final)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model5"))
    try:
        result = verify(cli.parse_args().folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        cli.error(str(exc))
    print("Verified release hashes, 26 fit cutoffs, normal ledgers, selection and final hurdles.")
    print(f"Selected policy closed {result['n']} trades for USD {result['net']:,.2f} net.")
    print("Private inputs, refits, stress paths and bootstrap intervals were not reproduced.")
