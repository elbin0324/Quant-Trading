"""Post-result accounting and fixed-horizon marks. Run python -m tools.m3_diagnose."""

import gzip
import json
from collections import defaultdict
from itertools import groupby
from pathlib import Path

import numpy as np

from quant.m2_sim import MAX_GAP, USD, jump, segment

HORIZONS = (30, 60, 300)


def locate(t, second):
    i = t.searchsorted(second)
    if i == len(t) or t[i] != second:
        raise ValueError(f"Missing observation at {second}")
    return i


def decompose(row, t, p):
    """Use the stop trigger, target confirmation or time print as a reference."""
    i, j, k = (locate(t, row[key]) for key in ("s", "entry_s", "exit_s"))
    if p[i] != row["mark"] or p[j] != row["entry"]:
        raise ValueError(f"Price mismatch for {row['id']}")
    factor = USD * row["side"]
    reference = p[k]
    cap = delay = through = 0.0
    if row["reason"] == "target":
        cap = factor * (row["target"] - p[k])
        if row["exit"] != row["target"] or cap > -0.25 * USD:
            raise ValueError("Unconfirmed target")
    elif row["reason"] == "stop":
        reference = p[locate(t, row["stop_trigger_s"])]
        through = factor * (reference - row["stop"])
        delay = factor * (p[k] - reference)
        if through > 0:
            raise ValueError("Stop had not triggered")
    elif row["reason"] != "time":
        raise ValueError("Expected the completed rank-only ledger without gap exits")
    parts = dict(
        mark_to_reference=factor * (reference - p[i]),
        entry_adjustment=factor * (p[i] - p[j]),
        limit_adjustment=cap,
        stop_delay=delay,
    )
    if sum(parts.values()) != row["gross"] or round(row["gross"] - row["cost"], 2) != row["net"]:
        raise ValueError(f"Unreconciled fill {row['id']}")
    return dict(**parts, stop_through=through, gross=row["gross"], cost=row["cost"], net=row["net"])


def marks(row, t, p):
    """First print at/after each horizon, respecting the original continuity clock."""
    i = locate(t, row["s"])
    end = segment(row["s"])
    moved = t[i]
    start = row["entry_s"]
    values = {}
    for h in HORIZONS:
        while t[i] < start + h:
            i += 1
            if i >= len(t) or t[i] >= end:
                return values, "end"
            if t[i] - t[i - 1] > MAX_GAP or t[i] - moved >= 180 or jump(p[i], p[i - 1]):
                return values, "gap"
            if p[i] != p[i - 1]:
                moved = t[i]
        values[h] = (p[i] - row["entry"]) * row["side"]
    return values, None


def aggregate(rows):
    return {k: round(float(sum(r[k] for r in rows)), 2) for k in rows[0]}


def interval(units):
    """Percentile bootstrap of net per trade. Columns are count and total net."""
    rng = np.random.default_rng(310)
    index = rng.integers(len(units), size=(5000, len(units)))
    n, net = np.asarray(units)[index].sum(axis=1).T
    return np.quantile(net[n > 0] / n[n > 0], [0.025, 0.975]).round(2).tolist()


def direction(rows, h):
    months = {r["date"][:7]: [0, 0.0] for r in rows}
    points = []
    for r in rows:
        if h in r["marks"]:
            move = r["marks"][h]
            points.append(move)
            pair = months[r["date"][:7]]
            pair[0] += 1
            pair[1] += move * USD - r["cost"]
    net = sum(v[1] for v in months.values())
    return dict(
        n=len(points),
        missing={
            k: sum(h not in r["marks"] and r["miss"] == k for r in rows) for k in ("end", "gap")
        },
        mean_points=round(float(np.mean(points)), 4),
        mean_gross=round(float(np.mean(points) * USD), 3),
        mean_net=round(net / len(points), 3),
        net_95=interval(list(months.values())),
        total_net=round(net, 2),
    )


def geometry(rows):
    def average(key):
        return round(sum(r[key] for r in rows) / len(rows), 3)

    return dict(
        fills=len(rows),
        structure=sum(r["plan"] == "structure" for r in rows),
        risk=average("risk_pts"),
        room=average("reward_pts"),
        narrower=sum(r["reward_pts"] < r["risk_pts"] for r in rows),
        below_cost=sum((r["target"] - r["entry"]) * r["side"] * USD <= r["cost"] for r in rows),
        forecast=average("forecast"),
        net=average("net"),
    )


def seconds(rows, key):
    by_day = defaultdict(lambda: [0, 0.0])
    for r in rows:
        if "exit" in (r.get("mes") or {}):
            pair = by_day[r["date"]]
            pair[0] += 1
            pair[1] += (r if key == "es" else r["mes"])["net"]
    days = sorted(by_day, key=lambda d: by_day[d][1], reverse=True)
    return dict(
        matches=sum(v[0] for v in by_day.values()),
        days=len(days),
        best_three=days[:3],
        net_excluding_best_days=[round(sum(by_day[d][1] for d in days[i:]), 2) for i in range(4)],
        mean_net_95=interval(list(by_day.values())),
    )


def main():
    path = Path("artifacts/model3")
    with gzip.open(path / "ledgers.json.gz") as f:
        rows = json.load(f)["activity"]
    paired = json.loads((path / "seconds.json").read_bytes())
    for day, trades in groupby(rows, key=lambda r: r["date"]):
        tape = np.load(Path("data/m2") / f"{day}.npy", allow_pickle=False)
        t, p = tape[:, 0], tape[:, 1]
        for row in trades:
            row["components"] = decompose(row, t, p)
            row["marks"], row["miss"] = marks(row, t, p)
    ordered = sorted(rows, key=lambda r: r["rank"])
    q = len(rows) // 4
    groups = {
        "all": rows,
        "magnet": [r for r in rows if r["family"] == "magnet"],
        "reject": [r for r in rows if r["family"] == "reject"],
        "lowest_rank": ordered[:q],
        "highest_rank": ordered[-q:],
    }
    results = {
        "accounting": {
            reason: aggregate([r["components"] for r in rows if reason in ("all", r["reason"])])
            for reason in ("all", "target", "stop", "time")
        },
        "pending_at_time": sum(
            r["reason"] == "time" and r["stop_trigger_s"] is not None for r in rows
        ),
        "direction": {k: {h: direction(groups[k], h) for h in HORIZONS} for k in ("all", "reject")},
        "geometry": {k: geometry(v) for k, v in groups.items()},
        "seconds_fills": len(paired),
        "seconds": {key: seconds(paired, key) for key in ("es", "mes")},
    }
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
