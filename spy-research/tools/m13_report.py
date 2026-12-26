"""Create the self-contained Model 13 frequency and trade explorer."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m13_account import ID, POLICIES, SCENARIOS, route
from tools.m13_study import OUT, manifest


def get(name):
    return json.loads((OUT / (name + ".json")).read_text())


def read(name):
    return pd.read_csv(OUT / (name + ".csv.gz"), float_precision="round_trip")


def block(rows, days, stats, events, blocking):
    records = [[] for _ in days]
    indexes = {d: i for i, d in enumerate(days)}
    for r in rows.itertuples(index=False):
        key = tuple(getattr(r, f) for f in ID)
        kind, level, level_count, vol, buy, sell, rule = events[key]
        records[indexes[r.date]].append(
            [
                r.trigger,
                r.side,
                kind,
                level,
                r.pts,
                None if pd.isna(r.entry_s) else int(r.entry_s),
                None if pd.isna(r.entry) else r.entry,
                int(r.exit_s),
                None if pd.isna(r.exit) else r.exit,
                r.reason,
                None if pd.isna(r.net) else round(100 * r.net),
                level_count,
                vol,
                buy if r.side == 1 else sell,
                int(r.side == rule),
            ]
        )
    series = []
    cash = 3_000_000
    for i, (day, attempts) in enumerate(zip(days, records, strict=True)):
        closed = [r for r in attempts if r[9] not in ("cancel", "unresolved")]
        total = sum(r[10] for r in closed)
        cash += total
        series.append([len(closed), cash, total, *blocking[day], attempts])
    if cash != round(stats["ending"] * 100) or sum(e[0] for e in series) != stats["n"]:
        raise ValueError("Display differs from account")
    return dict(stats=stats, series=series)


def payload():
    summary = get("summary")
    days = summary["days"]
    daily, ledger, offers = read("daily"), read("ledger"), read("offers")
    events = {
        tuple(getattr(r, f) for f in ID): (
            r.kind,
            r.level,
            int(r.x_level_count),
            round(2**r.x_volume_surge, 2) if r.x_volume_ok else None,
            r.p_long,
            r.p_short,
            r.rule,
        )
        for r in offers.itertuples(index=False)
    }
    if len(offers) != len(events):
        raise ValueError("Duplicate event")
    sources = daily.drop_duplicates("date").set_index("date").loc[days]
    data = dict(
        days=days,
        coverage=sources.coverage.tolist(),
        eligible=sources.eligible.tolist(),
        models={},
        exits=get("exits"),
        seconds=get("seconds"),
        signal=get("challenge")["normal"]["all"]["fills"],
    )
    for p in POLICIES:
        dest = data["models"][p] = {}
        for s in SCENARIOS:
            rows = ledger[(ledger.policy == p) & (ledger.scenario == s)]
            log = daily[(daily.policy == p) & (daily.scenario == s)]
            blocked = {
                r.date: [r.occupied, r.loss_budget, r.floor, r.halt]
                for r in log.itertuples(index=False)
            }
            dest[s] = block(rows, days, summary["accounts"][p][s], events, blocked)
            expected = log.set_index("date").loc[days, "equity"].to_numpy()
            if not np.array_equal(np.rint(expected * 100), [r[1] for r in dest[s]["series"]]):
                raise ValueError("Daily account chart mismatch")
    if (OUT / "prior-study.json").is_file():
        prior = get("prior-study")
        dest = data["models"]["prior"] = {}
        p = offers.merge(read("prior")[ID + ["prior_side"]], on=ID, how="left", validate="1:1")
        p["v13_side"] = np.where(p.v13_side == 0, 0, p.prior_side)
        for s in SCENARIOS:
            log = []
            rows = route(p, "model", s, log=log)
            blocks = defaultdict(Counter)
            for r in log:
                blocks[r["date"]][r["status"]] += 1
            counts = {
                d: [blocks[d][k] for k in ["occupied", "loss_budget", "floor", "halt"]]
                for d in days
            }
            dest[s] = block(rows, days, prior["accounts"][s], events, counts)
    return data


def render():
    data = payload()
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path("quant/m13_report.html").read_text()
    if template.count("__DATA__") != 1:
        raise ValueError("Template data slot missing")
    (OUT / "report.html").write_text(template.replace("__DATA__", encoded))
    manifest()


if __name__ == "__main__":
    render()
