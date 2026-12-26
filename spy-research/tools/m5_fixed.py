"""Decompose the frozen stack's final trades on fixed timestamps. No new policy or account."""

import argparse
import json
from collections import defaultdict
from math import fsum, isclose
from pathlib import Path

COST = 3.72
SIDES = {1: "long_", -1: "short_"}
FIELDS = ("entry_s", "entry", "stop", "stop_trigger_s", "exit_s", "exit", "reason", "gross")


def check(ok, label):
    if not ok:
        raise ValueError(f"Fixed-entry check failed at {label}")


def rows(cursor):
    names = [col[0] for col in cursor.description]
    return [dict(zip(names, values)) for values in cursor.fetchall()]


def load(folder):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        db.execute(
            """CREATE TEMP TABLE chosen AS
               SELECT * FROM read_csv_auto(?, types={'date':'VARCHAR'}) WHERE policy='stack'""",
            [str(folder / "final.csv")],
        )
        trades = rows(db.execute("SELECT * FROM chosen ORDER BY date, s"))
        pair = rows(
            db.execute(
                """SELECT p.* FROM read_parquet(?) AS p
                   SEMI JOIN chosen AS a ON a.date=p.date AND a.s=p.s""",
                [str(folder / "predictions-2026.parquet")],
            )
        )
    summary = json.loads((folder / "final.json").read_bytes())["table"]["stack"]["normal"]
    check(len(trades) == summary["attempts"] == summary["n"] > 0, "complete ledger")
    check(len({(r["date"], r["s"]) for r in trades}) == len(trades), "duplicate decision")
    for col in ("gross", "cost", "net"):
        check(round(fsum(r[col] for r in trades), 2) == summary[col], f"ledger {col}")
    paths = {(p["date"], p["s"], p["minutes"]): p for p in pair}
    check(len(paths) == len(pair), "duplicate prediction key")
    return trades, paths


def path(p, side):
    out = {field: p[SIDES[side] + field] for field in FIELDS}
    check(out["reason"] in ("time", "stop", "gap"), "unresolved comparison")
    check(p["s"] + 6 <= out["entry_s"] <= p["s"] + 15 and out["entry_s"] < out["exit_s"], "clock")
    check(out["stop"] == out["entry"] - side * p["pts"], "stop geometry")
    check(out["gross"] == side * 5 * (out["exit"] - out["entry"]), "path dollars")
    return out


def decompose(trades, paths):
    results, alternate = [], []
    for i, r in enumerate(trades):
        day, s, minutes, side = (r[k] for k in ("date", "s", "minutes", "side"))
        key = (day, s, minutes)
        check("2025-01-01" <= day <= "2026-12-11" and minutes in (10, 30) and side in SIDES, key)
        check(key in paths, f"missing prediction {key}")
        p = paths[key]
        check(
            r["detector"] == p["side"]
            and all(r[k] == p[k] for k in ("mark", "family", "level", "pts")),
            f"signal {key}",
        )
        check(
            isclose(r["D"], p["stack"])
            and isclose(r["C"], p["common"])
            and r["D"] * side + r["C"] > COST,
            f"forecast {key}",
        )
        actual, other = path(p, side), path(p, -side)
        check(all(actual[k] == r[k] for k in FIELDS), f"execution {key}")
        check(r["cost"] == COST and round(actual["gross"] - COST, 2) == r["net"], f"cost {key}")
        check(all(other[k] == r[k] for k in ("entry_s", "entry")), f"paired fill {key}")
        common = (p["long_gross"] + p["short_gross"]) / 2
        direction = side * (p["long_gross"] - p["short_gross"]) / 2
        check(common + direction == r["gross"] and common - direction == other["gross"], key)
        nxt = trades[i + 1] if i + 1 < len(trades) else None
        next_s = nxt["s"] if nxt and nxt["date"] == day else None
        results.append(
            dict(
                year=day[:4],
                minutes=minutes,
                stops=int(actual["reason"] == "stop") + int(other["reason"] == "stop"),
                gross=actual["gross"],
                opposite=other["gross"],
                common=common,
                direction=direction,
                forecast_direction=side * r["D"],
                forecast_common=r["C"],
                overlap=next_s is not None and other["exit_s"] > next_s,
                blocked=next_s is not None and other["exit_s"] + 300 > next_s,
            )
        )
        partner = paths.get((day, s, 40 - minutes))
        if partner is not None:
            alt = path(partner, side)
            check(all(alt[k] == r[k] for k in ("entry_s", "entry")), f"alternate fill {key}")
            alternate.append(dict(minutes=minutes, gross=r["gross"], alternate=alt["gross"]))
    check(len(results) == len(trades), "decision coverage")
    return results, alternate


def totals(data):
    out = {
        name: fsum(r[name] for r in data) for name in ("gross", "opposite", "common", "direction")
    }
    check(out["gross"] == out["common"] + out["direction"], "decomposition")
    cost = round(COST * len(data), 2)
    return dict(
        n=len(data),
        **out,
        cost=cost,
        net=round(out["gross"] - cost, 2),
        opposite_less_cost=round(out["opposite"] - cost, 2),
        forecast_direction=round(fsum(r["forecast_direction"] for r in data), 2),
        forecast_common=round(fsum(r["forecast_common"] for r in data), 2),
    )


def report(folder):
    results, alternate = decompose(*load(folder))
    out = dict(
        overall=totals(results),
        overlap=sum(r["overlap"] for r in results),
        blocked_including_cooldown=sum(r["blocked"] for r in results),
        matched_horizons={},
    )
    for field in ("year", "minutes", "stops"):
        groups = defaultdict(list)
        for r in results:
            groups[r[field]].append(r)
        out[field] = {k: totals(g) for k, g in groups.items()}
    for m in (10, 30):
        g = [r for r in alternate if r["minutes"] == m]
        out["matched_horizons"][m] = dict(
            n=len(g),
            chosen_gross=fsum(r["gross"] for r in g),
            alternate_gross=fsum(r["alternate"] for r in g),
            cost=round(len(g) * COST, 2),
        )
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=Path("artifacts/model5"))
    print(json.dumps(report(cli.parse_args().folder), sort_keys=True, indent=2, allow_nan=False))
