"""Independent, paired intraday SPY snapshot check on Model 8 price contacts."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD, sessions
from quant.m7_state import PLANS
from quant.sp_gamma import gamma

START, END = "2026-09-10", "2026-12-11"
OPEN, CLOSE = 55800, 79200
NY = ZoneInfo("America/New_York")
KEY = ["date", "s", "trigger", "plan"]
BUCKETS = ("same_day", "days_1_7")
PROTOCOL = "c4a7f45f7672893334adbd32f9bd861015f88500a4da89125f74a51d3e821837"


@dataclass
class Snapshot:
    regime: str
    market: float
    ready: float
    spot: float
    chain: pd.DataFrame


def clocks(day, feed, capture):
    """Convert both recorded timestamps into seconds from the 18:00 ET session start."""
    issued = datetime.fromisoformat(feed)
    logged = datetime.fromisoformat(capture)
    if logged.tzinfo is None:
        raise ValueError("Missing capture offset")
    delayed = issued.tzinfo is None
    if delayed:
        issued = issued.replace(tzinfo=timezone.utc)
    origin = datetime.fromisoformat(day).replace(tzinfo=NY).timestamp() - 21600
    market = issued.timestamp() - origin - 900 * delayed
    ready = max(issued.timestamp(), logged.timestamp()) - origin + 60
    return "delayed" if delayed else "current", market, ready


def snapshots(db, day, paths):
    """Read metadata even from files without eligible contracts, so missing maps cannot backfill."""
    db.read_parquet([str(p) for p in paths], filename=True, union_by_name=True).create_view(
        "chains", replace=True
    )
    meta = db.sql(
        "select distinct filename, symbol, feed_ts, capture_ts, spot from chains"
    ).fetchall()
    if len(meta) != len(paths) or any(sym != "SPY" for _, sym, *_ in meta):
        raise ValueError("Inconsistent SPY metadata")
    a = db.execute(
        """
        select filename, datediff('day', ?::date, expiry::date) as dte, strike,
               min(oi) filter (type = 'C') as calls, min(oi) filter (type = 'P') as puts,
               min(iv) filter (type = 'C') as civ, min(iv) filter (type = 'P') as piv,
               countif(type = 'C') as nc, countif(type = 'P') as np
        from chains where expiry::date between ?::date and ?::date + 7
        group by all order by filename, dte, strike
        """,
        [day] * 3,
    ).df()
    a = a.loc[(a.nc == 1) & (a.np == 1) & (a.calls >= 0) & (a.puts >= 0)].copy()
    a["oi"] = a.calls + a.puts
    groups = dict(tuple(a.groupby("filename")))
    books = []
    for name, _, feed, cap, spot in meta:
        regime, market, ready = clocks(day, feed, cap)
        if not OPEN <= market < CLOSE:
            continue
        if not 0 < spot < np.inf:
            raise ValueError("Invalid SPY underlying observation")
        g = groups.get(name, a.iloc[:0]).copy()
        g["iv"] = np.where(g.strike < spot, g.piv, g.civ)
        g = g.loc[
            g.iv.between(0.03, 3) & np.isfinite(g.oi) & (g.strike > 0),
            ["dte", "strike", "iv", "oi"],
        ]
        books.append(Snapshot(regime, market, ready, spot, g))
    if len({b.market for b in books}) != len(books):
        raise ValueError("Ambiguous market observation")
    return sorted(books, key=lambda b: b.market)


def pair(books, contact):
    available = [b for b in books if b.ready < contact]
    if len(available) < 2:
        return "missing_pair"
    old, new = available[-2:]
    if new.regime != old.regime or not 300 <= new.market - old.market <= 1800:
        return "incompatible_pair"
    if contact - new.market > 2100:
        return "stale"
    return old, new


def peaks(day, old, new, bucket):
    """Compare actual snapshots on identical keys. Change one input at a time at a fixed strike."""
    g = old.chain.merge(new.chain, on=["dte", "strike"], validate="one_to_one")
    g = g[(g.dte == 0 if bucket == "same_day" else g.dte.between(1, 7))]
    g = g[(g.strike / new.spot - 1).abs() <= 0.01 + 1e-12]
    if g.strike.nunique() < 5:
        return None
    strikes = g.strike.to_numpy()
    levels, inverse = np.unique(strikes, return_inverse=True)
    close = datetime.fromisoformat(day).replace(hour=16, tzinfo=NY)
    expiry = np.array(
        [CLOSE + (close + timedelta(days=int(i))).timestamp() - close.timestamp() for i in g.dte]
    )

    def weights(b, iv):
        years = (expiry - b.market) / (365 * 86400)
        return gamma(b.spot, strikes, iv.to_numpy(), years) * b.spot**2 / 1e6

    then, moved, refreshed = weights(old, g.iv_x), weights(new, g.iv_x), weights(new, g.iv_y)
    earlier, later = g.oi_x.to_numpy(), g.oi_y.to_numpy()
    stages = (then * earlier, moved * earlier, refreshed * earlier, refreshed * later)
    surface = np.vstack([np.bincount(inverse, weights=w) for w in stages])
    if not np.isfinite(surface).all() or np.any(surface.sum(axis=1) <= 0):
        return None
    k = int(surface[1].argmax())
    fixed = surface[:, k]
    return dict(
        mechanical=levels[k],
        latest=levels[surface[3].argmax()],
        spot_time=fixed[1] - fixed[0],
        volatility=fixed[2] - fixed[1],
        interest=fixed[3] - fixed[2],
        total=fixed[3] - fixed[0],
    )


def basis(tape, spy, s):
    """Model 3 synchronization checks immediately before contact. Exclude the contact mark."""
    i, j = tape[:, 0].searchsorted([s - 60, s])
    p = spy[i:j]
    t, es = tape[i:j, :2].T
    if len(p) < 12 or not np.isfinite(p).all() or np.ptp(p) < 0.01 or np.ptp(es) < 0.25:
        return None
    if s - t[-1] > 6 or np.diff(t).max() > 8:
        return None
    v = es - 10 * p
    b = np.median(v)
    if abs(b) > es[-1] * 0.03 or np.median(abs(v - b)) > 1.5 or abs(v[-1] - b) > 3:
        return None
    return b


def contacts(db, panel):
    # Do not open outcome columns until the comparisons and pairings are fixed.
    a = db.execute(
        """select date, s, trigger, plan, d, z_pts as pts, atr, price, trigger_mark
           from read_parquet(?) where date between ? and ?""",
        [str(panel), START, END],
    ).df()
    a["priority"] = a.plan.map(PLANS.index)
    a = a.sort_values(["date", "s", "trigger", "priority"]).drop_duplicates(["date", "s"])
    a = a[(a.s >= OPEN) & (a.trigger < CLOSE)].copy()
    a["family"] = np.where(a.plan.isin(["break", "retest"]), 1, -1)
    a["side"] = a.d * a.family
    if not a.date.isin(sessions(START, END)).all() or (a.trigger < a.s).any():
        raise ValueError("Unexpected session or trigger")
    return a


def classify(db, files, a, data):
    records = []
    counts = Counter()
    for day, g in a.groupby("date"):
        paths = [p for p in files if p.parent.name == day]
        if not paths:
            counts["missing_archive"] += len(g)
            continue
        books = snapshots(db, day, paths)
        tape = np.load(data / "m2" / (day + ".npy"), allow_pickle=False)
        context = np.load(data / "m3aux" / (day + ".npy"), allow_pickle=False)
        if len(context) != len(tape):
            raise ValueError("Misaligned context")
        cache = {}
        for row in g.itertuples(index=False):
            result = pair(books, row.s)
            if isinstance(result, str):
                counts[result] += 1
                continue
            old, new = result
            base = basis(tape, context[:, 1], row.s)
            if base is None:
                counts["basis_failure"] += 1
                continue
            counts["available"] += 1
            for bucket in BUCKETS:
                key = (old.market, new.market, bucket)
                if key not in cache:
                    cache[key] = peaks(day, old, new, bucket)
                values = cache[key]
                if values is None:
                    counts["unmapped_" + bucket] += 1
                    continue
                item = row._asdict()
                item.update(
                    **values,
                    bucket=bucket,
                    regime=new.regime,
                    prior=old.market,
                    market=new.market,
                    age=row.s - new.market,
                    lag=new.ready - new.market,
                )
                for name in ("latest", "mechanical"):
                    price = np.rint(4 * (10 * values[name] + base)) / 4
                    item[name + "_near"] = abs(price - row.price) <= row.atr
                    item[name + "_ahead"] = (price - row.trigger_mark) * row.side > 0
                records.append(item)
    return pd.DataFrame(records), dict(counts)


def matches(a):
    """Greedy time matching within one bucket. Never observe prices after the current contact."""
    chosen = {}
    previous = {}
    for i, row in zip(a.index, a.itertuples(index=False), strict=True):
        group = previous.setdefault((row.date, row.family, row.side), [])
        if not row.latest_near:
            group.append((row.trigger, i, row.pts))
            continue
        for candidate in sorted(group, reverse=True):
            trigger, j, pts = candidate
            if 0 < row.s - trigger <= 3600 and max(row.pts, pts) <= 1.5 * min(row.pts, pts):
                chosen[i] = j
                group.remove(candidate)
                break
    return chosen


def means(dates, net, normalized):
    """Resample entire dates, retaining both members of every comparison."""
    labels, ix = np.unique(dates, return_inverse=True)
    n = len(labels)
    if not n:
        return dict(n=0, days=0)
    pnl, y = np.asarray(net), np.asarray(normalized)
    ci = None
    if n >= 5:
        take = np.random.default_rng(8017).integers(n, size=(5000, n))
        total = np.bincount(ix, weights=pnl)[take].sum(axis=1)
        count = np.bincount(ix)[take].sum(axis=1)
        ci = np.quantile(total / count, [0.025, 0.975]).tolist()
    return dict(n=len(y), days=n, mean_net=pnl.mean(), gross_over_r=y.mean(), net_ci=ci)


def summarize(a):
    resolved = a.reason != "unresolved"
    f = a[resolved].copy()
    f["net"] = f.side * f.gross - np.where(f.reason == "cancel", 0, COST)
    f["scaled"] = f.side * f.gross / (USD * f.pts)
    gates = {}
    for key in ("all", "mechanical_near", "latest_near", "mechanical_ahead", "latest_ahead"):
        keep = f[key].to_numpy() if key != "all" else np.ones(len(f), bool)
        gates[key] = dict(
            kept=int(keep.sum()),
            **means(f.date, keep * f.net, keep * f.scaled),
            selected=means(f.date[keep], f.net[keep], f.scaled[keep]),
        )
    for suffix in ("near", "ahead"):
        d = f["latest_" + suffix].astype(int) - f["mechanical_" + suffix].astype(int)
        gates["update_" + suffix] = dict(
            added=int((d > 0).sum()),
            removed=int((d < 0).sum()),
            changed_days=int(f.date[d != 0].nunique()),
            **means(f.date, d * f.net, d * f.scaled),
        )
    matched = f[f.control.isin(f.index)]
    control = f.loc[matched.control].reset_index(drop=True)
    matched = matched.reset_index(drop=True)
    if not matched.date.equals(control.date):
        raise ValueError("Control from a different date")
    paired = dict(
        near=means(matched.date, matched.net, matched.scaled),
        far=means(control.date, control.net, control.scaled),
        difference=means(matched.date, matched.net - control.net, matched.scaled - control.scaled),
        unresolved_pairs=int(a.control.notna().sum() - len(matched)),
    )
    books = a.drop_duplicates(["date", "prior", "market"])
    if not np.allclose(books.spot_time + books.volatility + books.interest, books.total):
        raise ValueError("Unreconciled exposure attribution")
    components = {}
    for k in ("spot_time", "volatility", "interest", "total"):
        v = books[k]
        components[k] = dict(
            mean_abs_millions=float(v.abs().mean()),
            increases=int((v > 0).sum()),
            decreases=int((v < 0).sum()),
        )
    return dict(
        eligible=len(a),
        unresolved=int((~resolved).sum()),
        cancelled=int((f.reason == "cancel").sum()),
        age_seconds=a.age.quantile([0, 0.5, 1]).tolist(),
        median_feed_age_at_ready=float(books.lag.median()),
        observation_pairs=len(books),
        rotated_peaks=int((books.mechanical != books.latest).sum()),
        fixed_strike_changes=components,
        paired=paired,
        gates=gates,
    )


def study(archive, panel, data):
    text = Path("docs/m8-snapshots.md").read_bytes().split(b"\n## Results")[0].rstrip() + b"\n"
    if hashlib.sha256(text).hexdigest() != PROTOCOL:
        raise ValueError("Changed analysis protocol")
    files = sorted(p for p in archive.glob("*/SPY__*.parquet") if START <= p.parent.name <= END)
    digest = hashlib.sha256()
    for p in files:
        digest.update(p.relative_to(archive).as_posix().encode())
        digest.update(hashlib.sha256(p.read_bytes()).digest())
    with duckdb.connect(config={"threads": 1, "TimeZone": "UTC"}) as db:
        candidates = contacts(db, panel)
        a, exclusions = classify(db, files, candidates, data)
        control = {}
        for bucket in BUCKETS:
            control.update(matches(a[a.bucket == bucket]))
        a["control"] = a.index.map(control.get)
        outcomes = db.execute(
            """select date, s, trigger, plan, reason, gross from read_parquet(?)
               where date between ? and ?""",
            [str(panel), START, END],
        ).df()
    joined = a.join(outcomes.set_index(KEY), on=KEY, validate="many_to_one")
    if joined.reason.isna().any() or not joined.gross.isna().equals(joined.reason == "unresolved"):
        raise ValueError("Unexpected or missing payoff")
    summaries = {}
    for bucket, b in joined.groupby("bucket"):
        summaries[bucket] = dict(all=summarize(b))
        for regime, group in b.groupby("regime"):
            summaries[bucket][regime] = summarize(group)
    return dict(
        protocol_sha256=PROTOCOL,
        panel_sha256=hashlib.sha256(panel.read_bytes()).hexdigest(),
        archive_sha256=digest.hexdigest(),
        files=len(files),
        archive_dates=len({p.parent.name for p in files}),
        scheduled_days=len(sessions(START, END)),
        contacts=len(candidates),
        contact_days=candidates.date.nunique(),
        coverage=exclusions,
        comparisons=summaries,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--panel", type=Path, default=Path("artifacts/m8_private/2026.parquet"))
    cli.add_argument("--data", type=Path, default=Path("data"))
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    info = study(args.archive, args.panel, args.data)
    args.output.write_text(json.dumps(info, indent=2, allow_nan=False, sort_keys=True) + "\n")
