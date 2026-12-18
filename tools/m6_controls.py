"""Audit published Model 6 level pairs and independent first contacts before account limits."""

import argparse
import json
from collections import Counter
from math import fsum, isfinite
from pathlib import Path

from quant.m2_sim import COST
from quant.m6_levels import BIN, CLOSE, OPEN, RELEASE

PAIRS = {"cash": "shadow", "put": "strike"}
LEVELS = {"prior_cash_high": 1, "prior_cash_low": -1, "put_wall": -1}


def _key(row, book=None):
    return row["date"], row["level"], book or row["book"]


def _validate(menu):
    """Reconstruct the pairing without using the existence of a contact."""
    index = {_key(x): x for x in menu}
    if len(index) != len(menu):
        raise ValueError("Duplicate menu item")
    for row in menu:
        day, level, book = _key(row)
        primary = "put" if level == "put_wall" else "cash"
        start = RELEASE if primary == "put" else OPEN
        if (
            level not in LEVELS
            or book not in (primary, PAIRS[primary])
            or row["d"] != LEVELS[level]
            or row["asof"] >= day
            or row["start"] != start
            or row["end"] != CLOSE
            or not 0 < start - row["anchor_s"] <= (6 if primary == "put" else 10)
            or row["distance"] != abs(row["price"] - row["anchor"])
        ):
            raise ValueError("Invalid menu item")
        other = PAIRS[primary] if book == primary else primary
        peer = index.get(_key(row, other))
        if not row["matched"]:
            if peer is not None or book != primary:
                raise ValueError("Unmatched control")
            continue
        if (
            peer is None
            or not peer["matched"]
            or any(peer[k] != row[k] for k in ("anchor", "anchor_s", "asof", "source"))
            or row["distance"] // BIN != peer["distance"] // BIN
            or (row["price"] - row["anchor"]) * row["d"] <= 0
            or row["price"] == peer["price"]
        ):
            raise ValueError("Missing or incompatible matched level")
        if primary == "cash":
            if abs(peer["price"] - row["price"]) != 5:
                raise ValueError("Invalid cash shift")
        elif (
            row["strike"] >= row["spot"]
            or round(1000 * (row["strike"] - peer["strike"])) % 1000
            or round(4 * (row["strike"] * 10 + row["basis"])) / 4 != row["price"]
        ):
            raise ValueError("Invalid strike projection or grid")
    return index


def _contacts(rows, index):
    seen, touches = set(), {}
    for row in rows:
        key = _key(row)
        event = row["date"], row["book"], row["s"]
        item = index.get(key)
        if key in touches or event in seen:
            raise ValueError("Duplicate first contact")
        if (
            item is None
            or not item["matched"]
            or not item["start"] <= row["s"] < item["end"]
            or row["s"] % 60 < 2
            or any(row[k] != item[k] for k in ("price", "d", "distance", "strike", "anchor"))
            or row["touch_side"] != -item["d"]
            or row["quality"] not in ("aligned", "unverified")
        ):
            raise ValueError("Contact does not correspond to a published pair")
        reason, gross = row["touch_reason"], row["touch_gross"]
        if (
            reason not in ("time", "stop", "gap", "cancel", "unresolved")
            or (reason == "cancel" and gross != 0)
            or (reason != "unresolved" and not isfinite(gross))
            or (row["growth_ok"] and (not row["gamma_ok"] or not isfinite(row["growth"])))
        ):
            raise ValueError("Invalid first-contact result or exposure")
        seen.add(event)
        touches[key] = row
    return touches


def _divide(total, count):
    return round(total / count, 6) if count and total is not None else None


def _stats(rows):
    """Cancellations earn zero. An unresolved position leaves total dollars unknown."""
    reasons = Counter(x["touch_reason"] for x in rows)
    closed = [x["touch_gross"] for x in rows if x["touch_reason"] in ("time", "stop", "gap")]
    net = None if reasons["unresolved"] else round(fsum(closed) - COST * len(closed), 2)
    return dict(
        contacts=len(rows),
        closed=len(closed),
        cancelled=reasons["cancel"],
        unresolved=reasons["unresolved"],
        net=net,
        net_per_contact=_divide(net, len(rows)),
    )


def _growth(rows):
    buckets = {"positive": [], "nonpositive": [], "missing": []}
    for row in rows:
        name = "positive" if row["growth"] > 0 else "nonpositive"
        buckets[name if row["growth_ok"] else "missing"].append(row)
    return {
        name: dict(
            **_stats(group),
            rotation_observed=sum(x["rotation_ok"] for x in group),
            rotated=sum(x["rotated"] for x in group),
            current_peak=sum(x["still_wall"] for x in group),
        )
        for name, group in buckets.items()
    }


def summarize(menu, contacts=None):
    """Keep unvisited pairs in the denominator, including both sides of one-sided visits."""
    index = _validate(menu)
    hits = None if contacts is None else _contacts(contacts, index)
    report = {}
    for book, control in PAIRS.items():
        real = [x for x in menu if x["book"] == book]
        matched = [x for x in real if x["matched"]]
        peers = [index[_key(x, control)] for x in matched]
        n = len(matched)
        paired = list(zip(matched, peers, strict=True))
        summary = report[book] = dict(
            published=len(real),
            unmatched=len(real) - n,
            pairs=n,
            paired_days=len({x["date"] for x in matched}),
            paired_sources=dict(Counter(x["source"] for x in matched)),
            mean_distance={
                k: _divide(fsum(x["distance"] for x in group), n)
                for k, group in ((book, matched), (control, peers))
            },
            primary_nearer=sum(x["distance"] < y["distance"] for x, y in paired),
        )
        if hits is None:
            continue
        states = Counter((_key(x) in hits, _key(y) in hits) for x, y in paired)
        summary["visits"] = dict(
            neither=states[False, False],
            primary_only=states[True, False],
            control_only=states[False, True],
            both=states[True, True],
        )
        for name in (book, control):
            rows = [x for x in hits.values() if x["book"] == name]
            stats = summary[name] = _stats(rows)
            stats["contact_rate"] = _divide(len(rows), n)
            stats["net_per_published_pair"] = _divide(stats["net"], n)
            if book == "put":
                stats["fixed_strike_5m"] = _growth(rows)
    return report


def _read(db, folder, year, kind):
    table = db.read_parquet(str(folder / f"{year}-{kind}.parquet"))
    names = table.columns
    rows = [dict(zip(names, row, strict=True)) for row in table.fetchall()]
    if not rows or any(x["date"][:4] != str(year) for x in rows):
        raise ValueError("Missing or mismatched annual panel")
    return rows


def report(folder, start, end, menus_only=False, by_year=False):
    import duckdb

    if not 2020 <= start <= end <= 2026:
        raise ValueError("Expected inclusive year bounds within 2020–26")
    menu, contacts, annual = [], [], {}
    with duckdb.connect(config={"threads": 1}) as db:
        for year in range(start, end + 1):
            items = _read(db, folder, year, "menu")
            events = None if menus_only else _read(db, folder, year, "controls")
            if by_year:
                annual[str(year)] = summarize(items, events)
            menu.extend(items)
            contacts.extend(events or [])
    out = dict(start=start, end=end, overall=summarize(menu, None if menus_only else contacts))
    if by_year:
        out["annual"] = annual
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=Path("artifacts/m6panels"))
    cli.add_argument("--start", type=int, default=2020)
    cli.add_argument("--end", type=int, default=2026)
    cli.add_argument("--menus-only", action="store_true")
    cli.add_argument("--by-year", action="store_true")
    print(json.dumps(report(**vars(cli.parse_args())), indent=2, allow_nan=False))
