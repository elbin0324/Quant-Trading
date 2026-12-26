"""Rebuild development decisions on prefixes and compare their saved feature columns."""

import csv
from collections import Counter
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd

from quant import m4_market, m5_events, m5_exits, m5_market, m5_panel, m5_quality
from quant.m3_replay import context, tape
from quant.m4_replay import DATA

DAYS = ("2020-02-06", "2021-11-18", "2022-02-16", "2023-11-21")


def earlier_books(day):
    """Recompute references without reading the decision day or any later ES file."""
    earlier = (
        (f.stem, m4_market.book(np.load(f, allow_pickle=False), False))
        for f in sorted((DATA / "m3bars").glob("*.npy"))
        if f.stem < day
    )
    for d, levels, state in m4_market.references(chain(earlier, [(day, None)])):
        if d == day:
            return levels, state
    raise AssertionError("No earlier references")


def truncate(day, s, folder):
    for name in ("m3bars", "m4flow", "m3walls"):
        a = context(DATA, name, day)
        if a is None:
            continue
        if name == "m3walls":
            # Slot k uses marks strictly earlier than 09:30 + 5k minutes.
            a = a[: max(0, (s - 55800) // 300 + 1)]
        else:
            a = a[60 * (a[:, 0] + 1) + 2 <= s]
        (folder / name).mkdir()
        np.save(folder / name / (day + ".npy"), a, allow_pickle=False)
    for name in ("m4macro.csv", "m4news.csv"):
        with (DATA / name).open() as source, (folder / name).open("w", newline="") as out:
            rows = csv.DictReader(source)
            writer = csv.DictWriter(out, fieldnames=rows.fieldnames)
            writer.writeheader()
            for row in rows:
                if row["date"] != day:
                    continue
                if "asof" in row and row["asof"] >= day:
                    raise AssertionError("Volatility close from the future")
                if "s" not in row or int(row["s"]) + 60 <= s:
                    writer.writerow(row)


def saved(day, fields, name="events"):
    """Read only decision-time fields. Neither exits nor P&L enter the check."""
    path = m5_panel.STORE / f"{day[:4]}-{name}.parquet"
    with duckdb.connect(config={"threads": 1}) as db:
        table = db.read_parquet(str(path)).filter(f"date = '{day}'")
        return table.project(", ".join(f'"{key}"' for key in fields)).order("s, minutes").df()


def check_grid(day, a):
    fields = list(m5_market.FEATURES)
    grid = saved(day, ["s", "minutes", *fields], name="grid")
    s, inverse = np.unique(grid.s.to_numpy(), return_inverse=True)
    idx = a[:, 0].searchsorted(s)
    np.testing.assert_array_equal(a[idx, 0], s)
    quality = m5_quality.assess(day, a, idx)
    if not quality.ok.all():
        raise AssertionError("Saved grid includes excluded observations")
    singles = [m5_market.features(day, a[: i + 1], [i]) for i in idx]
    np.testing.assert_array_equal(pd.concat(singles).to_numpy()[inverse], grid[fields].to_numpy())
    return Counter(grid_times=len(idx), grid_rows=len(grid))


def check(day, refs):
    # A complete replay follows the reconstruction path used in the study.
    a, _ = tape(DATA, day, False)
    t, p = a[:, 0], a[:, 1]
    events = list(m5_events.stream(day, a, refs))
    idx = np.array([e["i"] for e in events], int)
    g = m5_market.features(day, a, idx)
    quality = m5_quality.assess(day, a, idx)
    prior = earlier_books(day)
    np.testing.assert_equal(prior, refs)
    counts = Counter(events=len(events))
    counts.update(check_grid(day, a))
    rows, cuts = [], {}
    for j, e in enumerate(events):
        i, s = e["i"], e["s"]
        # Each individual row should also reproduce the vectorized result.
        prefix = a[: i + 1]
        state = m5_market.features(day, prefix, [i])
        np.testing.assert_array_equal(state.iloc[0].to_numpy(), g.iloc[j].to_numpy())
        x = m5_panel.cleaned(e, prefix[:, 0], prefix[:, 1])
        np.testing.assert_equal(x, m5_panel.cleaned(e, t, p))
        if not quality.ok.iat[j] or s % 60 < 2:
            continue
        base = dict(
            date=day,
            quality=quality.quality.iat[j],
            **{k: e[k] for k in m5_panel.FIELDS},
            **x,
            **state.iloc[0].to_dict(),
        )
        used = False
        for m in m5_exits.MINUTES:
            pts = m5_exits.distance(e["atr"], m)
            if pts is not None and m5_exits.eligible(day, s, m):
                rows.append(dict(**base, minutes=m, pts=pts))
                used = True
        if used:
            counts["usable"] += 1
            counts["opening_seen"] += int(x["x_market_opening_seen"])
            counts["opening_removed"] += int(
                e["x"]["market_opening_seen"] and not x["x_market_opening_seen"]
            )
            for lo, hi in (
                (0, 55800),
                (55800, 57600),
                (57600, 59400),
                (59400, 79200),
                (80100, 81000),
            ):
                if lo <= s < hi:
                    cuts.setdefault(lo, j)
    expected = pd.DataFrame(rows)
    pd.testing.assert_frame_equal(
        expected, saved(day, expected.columns), check_dtype=False, check_exact=True
    )
    counts["saved_rows"] = len(rows)
    counts["evenings"] = int(80100 in cuts)
    for j in cuts.values():
        e = events[j]
        prefix = a[: e["i"] + 1]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            truncate(day, e["s"], folder)
            replay = list(m5_events.stream(day, prefix, prior, folder=folder))
            np.testing.assert_equal(replay, events[: j + 1])
            current = m5_quality.assess(day, prefix, idx[: j + 1], data=folder)
            pd.testing.assert_frame_equal(current, quality.iloc[: j + 1], check_exact=True)
        counts["truncated_replays"] += 1
        counts["events_rechecked"] = j + 1
    return counts


def run():
    history = m4_market.prior_days(DATA, max(DAYS))
    total = Counter()
    for day in DAYS:
        c = check(day, history[day])
        print(day, dict(c), flush=True)
        total.update(c)
    if total["evenings"] < 2 or not total["opening_seen"] or not total["opening_removed"]:
        raise AssertionError("Required late or cash-open cases missing")
    print("Prefix checks passed", dict(total))


if __name__ == "__main__":
    run()
