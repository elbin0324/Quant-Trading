"""Check a published Model 3 release without raw history or research dependencies."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import date
from itertools import groupby
from math import isclose, isfinite
from pathlib import Path

VARIANTS = ("full", "no_memory", "count_only", "no_context", "no_walls", "linear")
POLICIES = ("full", "activity", *VARIANTS[1:], "delay", "extra")
QUARTERS = [f"{year}-{month:02}-01" for year in range(2021, 2027) for month in (1, 4, 7, 10)]
FILES = {
    "report.html",
    "stats.json",
    "trades.csv",
    "audit.json",
    "seconds.json",
    "detail.json.gz",
    "ledgers.json.gz",
} | {f"fits/{q}-{v}.json" for q in QUARTERS for v in VARIANTS}
COLUMNS = (
    "policy id date s side family level price plan mark entry_s entry target stop "
    "horizon exit_s exit reason hold_s gross cost net mfe_pts mae_pts forecast rank threshold"
).split()


def check(condition, where):
    if not condition:
        raise ValueError(f"Failed verification at {where}")


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rb") as f:
        return json.load(f)


def manifest(root):
    # Only open fixed release paths. Never follow a path supplied by the manifest.
    path = root / "sha256.json"
    check(not path.is_symlink() and not (root / "fits").is_symlink(), "unsafe path")
    hashes = read(path)
    check(isinstance(hashes, dict) and set(hashes) == FILES, "manifest coverage")
    for name in sorted(FILES):
        path = root / name
        check(not path.is_symlink() and path.is_file(), name)
        with path.open("rb") as f:
            check(hashlib.file_digest(f, "sha256").hexdigest() == hashes[name], name)


def models(root, stats):
    cuts = {}
    history = ["2020-07-01", "2020-10-01"]
    for q, summary in zip(QUARTERS, stats["forecasts"], strict=True):
        for variant in VARIANTS:
            name = f"fits/{q}-{variant}.json"
            m = read(root / name)
            check(
                m["version"] == "mes-action-value-3"
                and m["variant"] == variant
                and m["asof"] == q
                and m["fee"] == 3.72
                and m["target_per_day"] == 2.25,
                name,
            )
            check(
                date.fromisoformat(history[-1])
                <= date.fromisoformat(m["trained_through"])
                < date.fromisoformat(q),
                f"training cutoff {name}",
            )
            folds = m["folds"]
            check(
                [f["quarter"] for f in folds] == history
                and sum(f["chosen"] for f in folds) == m["n_calibration"],
                f"calibration {name}",
            )
            for f, nxt in zip(folds, folds[1:] + [{"train": m["n_train"]}]):
                check(
                    0 < f["chosen"] <= f["scored"] and f["train"] + f["scored"] == nxt["train"],
                    name,
                )
            n = len(m["features"])
            params = m["params"]
            check(
                n == len(set(m["features"]))
                and n > 0
                and all(len(params[k]) == n for k in ("mean", "scale", "coef"))
                and len(params["trees"]) == (0 if variant == "linear" else 32),
                name,
            )
            if variant == "full":
                check(
                    n == stats["features"]
                    and summary["asof"] == q
                    and all(m[k] == value for k, value in summary.items()),
                    f"forecast {q}",
                )
                full_folds = folds
            else:
                check(folds == full_folds, f"training sample {name}")
            check(isfinite(m["threshold"]), name)
            cuts[q, variant] = m["threshold"]
        history.append(q)
    return cuts


def fill(row, side, signal, fee, delay):
    check(
        signal + delay <= row["entry_s"] < row["exit_s"]
        and row["hold_s"] == row["exit_s"] - row["entry_s"],
        "fill chronology",
    )
    check(row["reason"] in {"stop", "time", "gap", "target"}, "exit reason")
    if row["reason"] == "stop":
        check(row["entry_s"] <= row["stop_trigger_s"] <= row["exit_s"] - delay // 2, "stop delay")
    gross = (row["exit"] - row["entry"]) * 5 * side
    check(
        isclose(row["cost"], fee, rel_tol=1e-14)
        and row["gross"] == gross
        and row["net"] == round(gross - fee, 2),
        "trade arithmetic",
    )


def ledger(policy, rows, audit, days, cuts):
    def key(r):
        return r["date"], r["s"]

    check(rows == sorted(rows, key=key), f"{policy} chronology")
    variant = policy if policy in VARIANTS else "full"
    for day, trades in groupby(sorted(rows + audit, key=key), key=lambda r: r["date"]):
        check(day in days, f"session {day}")
        quarter = max(q for q in QUARTERS if q <= day)
        cutoff = cuts[quarter, variant]
        fills = net = released = 0
        locked = False
        for attempts, r in enumerate(trades, 1):
            s = r["s"]
            check(
                not locked
                and attempts <= 5
                and fills < 3
                and net > -100
                and released <= s < r["exit_s"] <= 82800,
                f"limits {policy} {day}",
            )
            check(
                r["id"] == f"{day}/{s}/{r['plan']}"
                and r["side"] in (-1, 1)
                and r["plan"] in ("quick", "structure"),
                "attempt identity",
            )
            side = r["side"]
            check(
                r["risk"] == 5 * r["risk_pts"]
                and 1.5 <= r["risk_pts"] <= 12
                and (r["mark"] - r["stop"]) * side == r["risk_pts"]
                and (r["target"] - r["mark"]) * side == r["reward_pts"] >= 1.5,
                "bracket",
            )
            check(
                r["rank"] >= r["threshold"] == cutoff
                and isfinite(r["forecast"])
                and isclose(r["rank"] * r["risk"], r["forecast"], abs_tol=1e-10)
                and (policy != "full" or r["forecast"] > 0),
                f"selection {r['id']}",
            )
            locked = r["reason"] in ("gap", "unresolved")
            released = r["exit_s"] + 1
            delay = 12 if policy == "delay" else 6
            if "policy" in r:
                check("exit" not in r and r["reason"] in ("cancel", "unresolved"), "audit")
                if locked:
                    check(s + delay <= r["entry_s"] < r["exit_s"], "unresolved")
                else:
                    check(r["gross"] == r["cost"] == r["net"] == 0, "cancel")
                continue
            fill(r, side, s, 6.22 if policy == "extra" else 3.72, delay)
            if r["reason"] == "target":
                check(r["exit"] == r["target"], "target price")
            fills += 1
            released = r["exit_s"] + 300
            net = round(net + r["net"], 2)


def trace(row, detail):
    points = detail["trace"]
    prices = dict(points)
    check(list(prices) == sorted(prices) and len(points) == len(prices), "trace order")
    check(prices[row["s"]] == row["mark"] and prices[row["entry_s"]] == row["entry"], "trace entry")
    last = prices[row["exit_s"]]
    if row["reason"] == "target":
        check((last - row["target"]) * row["side"] >= 0.25, "target confirmation")
    else:
        check(last == row["exit"], "trace exit")


def compare_csv(path, ledgers):
    with path.open(newline="", encoding="utf-8") as f:
        rows = csv.reader(f)
        check(next(rows, None) == COLUMNS, "CSV header")
        for policy in POLICIES:
            for r in ledgers[policy]:
                check(
                    next(rows, None) == [policy] + [str(r[k]) for k in COLUMNS[1:]],
                    f"CSV {r['id']}",
                )
        check(next(rows, None) is None, "extra CSV rows")


def verify(folder):
    root = Path(folder)
    manifest(root)
    stats = read(root / "stats.json")
    days = set(stats["days"])
    check(sorted(days) == stats["days"] and max(days) == stats["last"], "calendar")
    cuts = models(root, stats)
    totals = Counter()
    for year in stats["byyear"].values():
        totals.update(year)
    check(
        totals == {k: v for k, v in stats["totals"].items() if not k.startswith("all_")},
        "annual totals",
    )
    count = totals["opportunities"] - stats["byyear"]["2020"]["opportunities"]
    check(
        count
        == stats["study"]["overall"]["count"]
        + sum(stats["totals"].get("all_" + k, 0) for k in ("cancel", "unresolved")),
        "opportunity totals",
    )
    ledgers = read(root / "ledgers.json.gz")
    audit = read(root / "audit.json")
    details = read(root / "detail.json.gz")
    check(set(ledgers) == set(POLICIES) and all(r["policy"] in ledgers for r in audit), "policies")
    for reason, key in (("cancel", "cancels"), ("unresolved", "unresolved")):
        check(Counter(r["policy"] for r in audit if r["reason"] == reason) == stats[key], key)
    ids = set()
    for policy, rows in ledgers.items():
        check(all("policy" not in r for r in rows), "unexpected policy field")
        ledger(policy, rows, [r for r in audit if r["policy"] == policy], days, cuts)
        if policy in ("activity", "full"):
            for r in rows:
                ids.add(r["id"])
                trace(r, details[r["id"]])
    check(ids == details.keys(), "detail coverage")
    compare_csv(root / "trades.csv", ledgers)
    secondary = read(root / "seconds.json")
    ledger("activity", secondary, [], days, cuts)
    pairs = [r for r in secondary if "exit" in (r["mes"] or {})]
    for r in pairs:
        fill(r["mes"], r["side"], r["s"], 3.72, 6)
    sample = stats["seconds"]
    check(
        len(secondary) == sample["activity"]
        and len(pairs) == sample["fills"]
        and isclose(sum(r["net"] for r in pairs), sample["es_net"])
        and isclose(sum(r["mes"]["net"] for r in pairs), sample["mes_net"]),
        "secondary totals",
    )
    return {p: (len(rows), round(sum(r["net"] for r in rows), 2)) for p, rows in ledgers.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model3"))
    results = verify(parser.parse_args().folder)
    print("Verified 144 fits, ledgers, audit, traces, CSV and secondary one-second comparison.")
    for policy, (n, net) in results.items():
        label = "primary" if policy == "full" else "secondary"
        print(f"{policy} ({label})  {n:,} fills  {net:,.2f} USD net")
