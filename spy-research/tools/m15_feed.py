"""Compare original, retimed and alternate minute marks on the V14 ordinary account."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m15_feed as feed
from quant.m2_sim import USD
from quant.m5_exits import STALE, TICK
from quant.m5_panel import dump
from tools.m13_challenge import DRAWS, SEED, Months

SOURCE = Path("artifacts/model14")
OUT = Path("artifacts/model15")
ZIP_HASH = "ca8a16154450fbfc420dd4e0fe768869529a3fd3bbf7cb66af5ba34a965f2464"


def tally(frame, status):
    out = {}
    for key, group in frame.groupby(status):
        settled = group.reason.isin(feed.SETTLED)
        out[key] = dict(
            orders=len(group),
            settled=int(settled.sum()),
            original=round(group.net[settled].sum(), 2) if settled.any() else None,
        )
    return out


def discrepancies(a, name, other, delta):
    """Signed return differences can conceal large changes on individual trades."""
    diff = np.column_stack(
        [a[f"{name}_{leg}_ticks"] - a[f"{other}_{leg}_ticks"] for leg in feed.LEGS]
    )
    error = abs(diff)
    agree = (error <= 1).all(axis=1)
    return dict(
        endpoints=error.size,
        equal=int((error == 0).sum()),
        within_tick=int((error <= 1).sum()),
        abs_ticks_p50_p95_max=np.quantile(error, [0.50, 0.95, 1]).tolist(),
        abs_dollars_p50_p95_max=np.quantile(abs(delta), [0.50, 0.95, 1]).tolist(),
        equal_return=int((delta == 0).sum()),
        paired_within_tick=int(agree.sum()),
        original_within_tick=round(a.net[agree].sum(), 2),
        change_within_tick=round(delta[agree].sum(), 2),
        change_outside_tick=round(delta[~agree].sum(), 2),
    )


def agreement_cells(a, values):
    """Stratification by future exit agreement is retrospective and cannot select trades."""
    entry, exit_ = [
        (a[f"annual_{leg}_ticks"] - a[f"snap_{leg}_ticks"]).abs().le(1) for leg in feed.LEGS
    ]
    groups = dict(entry=entry, exit=exit_, both=entry & exit_, exit_disagrees=~exit_)
    return {
        key: dict(
            n=int(mask.sum()),
            stops=int(a.reason[mask].eq("stop").sum()),
            **{k: round(values[k][mask].sum(), 2) for k in ("original", "snap", "annual")},
        )
        for key, mask in groups.items()
    }


def sample(frame, days, *, dated=False, recent=False):
    """Paired whole-month bootstrap on the source overlap, denominated in matched trades."""
    start, stop = feed.DATED if dated else feed.ANNUAL
    if recent:
        start = "2025-01-01"
    calendar = [day for day in days if start <= day <= stop]
    mask = frame["dated_status" if dated else "status"].eq("matched")
    a = frame.loc[mask & frame.date.isin(calendar)].reset_index(drop=True)
    if a.empty:
        return dict(n=0)
    sources = feed.SOURCES if dated else feed.SOURCES[:2]
    clock = {}
    values = dict(original=a.net)
    for name in sources:
        move = a[name + "_exit_ticks"] - a[name + "_entry_ticks"]
        values[name] = a.net + USD * TICK * a.side * move
        if name != "snap":
            clock[name] = {
                k: int(a[f"{name}_clock_{k}"].sum()) for k in ("n", "prev", "same", "next")
            }
    values["retiming"] = values["snap"] - a.net
    values["source"] = values["annual"] - values["snap"]
    values["combined"] = values["annual"] - a.net
    contrasts = {"source": ("annual", "snap")}
    if dated:
        values["dated_source"] = values["dated_es"] - values["annual"]
        values["micro"] = values["dated_mes"] - values["dated_es"]
        contrasts.update(dated_source=("dated_es", "annual"), micro=("dated_mes", "dated_es"))
    months = Months(calendar, a.date)
    means = months.means(np.ones(len(a), dtype=bool), **values)
    lag = a[["snap_entry_lag", "snap_exit_lag"]].to_numpy()
    flat = a[["snap_entry_flat_s", "snap_exit_flat_s"]].to_numpy()
    return dict(
        n=len(a),
        first_day=calendar[0],
        last_day=calendar[-1],
        calendar_months=months.counts.shape[1],
        days_with_pairs=a.date.nunique(),
        totals={k: round(v.sum(), 2) for k, v in values.items()},
        per_trade=means,
        distinct_endpoints=len(
            set(zip(a.date, a.entry_minute, strict=True))
            | set(zip(a.date, a.exit_minute, strict=True))
        ),
        lag_seconds_p50_p95_max=np.quantile(lag, [0.50, 0.95, 1]).tolist(),
        flat_at_least_180s=int((flat == STALE).sum()),
        clock_within_tick=clock,
        within_tick=agreement_cells(a, values),
        discrepancies={k: discrepancies(a, x, y, values[k]) for k, (x, y) in contrasts.items()},
        by_reason={
            reason: dict(n=len(g), **{k: round(v.loc[g.index].sum(), 2) for k, v in values.items()})
            for reason, g in a.groupby("reason")
        },
    )


def study(orders, records, days):
    if not days or days != sorted(set(days)) or not set(orders.date).issubset(days):
        raise ValueError("Calendar does not cover V14")
    frame = feed.validate(orders, records)
    return dict(
        dated_zip_sha256=ZIP_HASH,
        draws=DRAWS,
        seed=SEED,
        coverage=tally(frame, "status"),
        coverage_recent=tally(frame.loc[frame.date >= "2025-01-01"], "status"),
        coverage_dated=tally(frame.loc[frame.date.between(*feed.DATED)], "dated_status"),
        broad=sample(frame, days),
        recent=sample(frame, days, recent=True),
        dated=sample(frame, days, dated=True),
    )


def write(root=OUT, *, source=SOURCE, rebuild=False, data=Path("data"), dated=None):
    ledger = pd.read_csv(source / "ledger.csv.gz", float_precision="round_trip")
    orders = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq("normal")]
    days = json.loads((source / "summary.json").read_text())["days"]
    output = root / "feed.csv.gz"
    if rebuild:
        archive = dated or (data / "tednovak.zip")
        if hashlib.sha256(archive.read_bytes()).hexdigest() != ZIP_HASH:
            raise ValueError("Expect pinned Novak ZIP")
        quotes = feed.contracts(pd.read_csv(archive))
        records = feed.collect(orders, data, quotes)
        result = study(orders, records, days)
        root.mkdir(parents=True, exist_ok=True)
        records.to_csv(
            output, index=False, float_format="%.0f", compression={"method": "gzip", "mtime": 0}
        )
    else:
        result = study(orders, pd.read_csv(output), days)
    dump(root / "feed.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=OUT)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--dated", type=Path, help="pinned 2023–24 ES/MES ZIP")
    parser.add_argument("--rebuild", action="store_true")
    result = write(**vars(parser.parse_args()))
    for key in ("broad", "recent", "dated"):
        row = result[key]
        print(key, row["n"], json.dumps(row.get("totals")))
