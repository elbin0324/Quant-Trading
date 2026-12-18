"""Audit Model 9 exits on fixed fills, without changing any account."""

import argparse
import json
from collections import Counter
from hashlib import file_digest
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD, read
from quant.m5_exits import _continuous, _last_move, end
from quant.m6_account import SCENARIOS, STAGES
from quant.m7_exit import BUFFER
from quant.m9_account import BASIS, PATH, PRIMARY, TERMS
from quant.m9_events import FAMILIES
from quant.m9_exit import EXITS, replay

DELAYS = {"normal": 6, "both": 12}


def money(amount):
    return round(float(amount), 2)


def _without_target(t, p, row, delay, e, due, timeout, cut, gap):
    """Replay protection from entry, including during the original target delay.

    quick needs its own ten-minute timeout. Extending it to the runner's
    90 minutes would confound the target change with a different deadline.
    """
    k, reason = timeout, "time"
    crossed = np.flatnonzero(row.side * (p[e : min(timeout, cut)] - row.stop) <= 0)
    if len(crossed):
        ready = int(t[e + crossed[0]]) + delay // 2
        if ready <= due:
            k, reason = int(t.searchsorted(ready)), "stop"
    if k >= cut:
        k, reason = gap, "gap" if gap is not None else "unresolved"
    if k is None:
        return dict(alt_reason=reason, alt_s=None, alt_exit=None, alt_net=None, delta=None)
    net = money(row.side * (p[k] - row.entry) * USD - row.cost)
    return dict(
        alt_reason=reason,
        alt_s=int(t[k]),
        alt_exit=float(p[k]),
        alt_net=net,
        delta=money(net - row.net),
    )


def observe(t, p, row):
    """Verify one recorded order, then trace outcomes under unchanged clocks."""
    delay = DELAYS[row.scenario]
    paths = replay(t, p, row, delay)
    selected = paths[row.method]
    for col in TERMS + PATH:
        actual, expected = getattr(row, col), selected[col]
        if not (pd.isna(actual) and expected is None) and actual != expected:
            raise ValueError(f"Ledger mismatch {row.date} {row.trigger} {col}")
    if row.reason in {"cancel", "unresolved"}:
        return dict(reason=row.reason, family=row.family)
    if row.cost != SCENARIOS[row.scenario][1] / 100 or money(row.gross - row.cost) != row.net:
        raise ValueError("Inconsistent cost or net")
    i, e, x = t.searchsorted([row.trigger, int(row.entry_s), int(row.exit_s)])
    limit = end(row.date, row.trigger)
    due = min(int(row.entry_s + 60 * row.max_minutes), limit - BUFFER)
    k = int(t.searchsorted(due))
    upper = min(k + 1, int(t.searchsorted(limit)))
    cut, gap = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    b = None if pd.isna(row.barrier_s) else int(t.searchsorted(int(row.barrier_s)))
    # Separately count gains before the first order, excluding its trigger
    # and the delayed fill. A mark can cover costs without being executable.
    free = min(x, cut, k, b if b is not None else k)
    high_free = (row.side * (p[e:free] - row.entry)).max() * USD
    win = getattr(row, "win_" + row.method, None)
    r = {
        key: getattr(row, key)
        for key in BASIS
        + TERMS
        + "level method trigger_mark entry_s entry exit_s exit reason high low gross cost net stop".split()
    }
    r.update(
        barrier_s=None if b is None else int(t[b]),
        breach=None if b is None else float(p[b]),
        due=due,
        high_free=float(high_free),
        forecast_win=win,
        target=None if pd.isna(row.target) else row.target,
        target_pts=None if pd.isna(row.target_pts) else row.target_pts,
    )
    if row.reason == "stop":
        # Price attribution in signed gross dollars. A positive delay
        # contribution means price improved between the breach and fill.
        overshoot = row.side * (p[b] - row.stop) * USD
        wait = row.side * (row.exit - p[b]) * USD
        if overshoot > 0 or overshoot + wait != row.gross + row.stop_pts * USD:
            raise ValueError("Stop slippage did not reconcile")
        r.update(overshoot=float(overshoot), wait=float(wait), slippage=float(overshoot + wait))
        if k >= cut:
            r.update(status="interrupted" if gap is not None else "missing")
            return r
        # Recovery marks must be strictly after the stop fill and by the
        # deadline. A delayed time fill can be one observation later.
        held = row.side * (p[e : k + 1] - row.entry)
        start = x - e + 1
        after = held[start : t.searchsorted(due, side="right") - e]
        green = np.flatnonzero(after * USD > row.cost)
        bad = -1.5 * row.stop_pts
        r.update(
            status="continuous",
            revisit=bool((after >= 0).any()),
            green=bool(len(green)),
            green_first=bool(len(green) and held[: start + green[0]].min() > bad),
            adverse_15=bool(held.min() <= bad),
            adverse_20=bool(held.min() <= -2 * row.stop_pts),
            later_15=bool((after <= bad).any()),
            newly_15=bool((after <= bad).any() and held[:start].min() > bad),
            held_s=int(t[k]),
            held_exit=float(p[k]),
            held_net=money(held[-1] * USD - row.cost),
            delta=money(held[-1] * USD - row.gross),
        )
    elif row.reason == "target":
        alt = _without_target(t, p, row, delay, e, due, k, cut, gap)
        if row.method != "quick":
            other = paths["uncap" if row.method == "base" else "runner"]
            if (
                alt["alt_reason"] != other["reason"]
                or alt["alt_exit"] != other["exit"]
                or (alt["alt_s"] is not None and alt["alt_s"] != other["exit_s"])
            ):
                raise ValueError("Fixed-stop comparison disagrees with replay")
        if alt["alt_s"] is not None and alt["alt_s"] < row.exit_s:
            raise ValueError("Removing the first order advanced the exit")
        r.update(alt)
    return r


def paired(rows):
    """The two directions of a paired change can be large even when net is small."""
    delta = [r["delta"] for r in rows]
    return dict(
        n=len(rows),
        improved=sum(v > 0 for v in delta),
        worsened=sum(v < 0 for v in delta),
        unchanged=delta.count(0),
        upside=money(sum(max(0, v) for v in delta)),
        downside=money(sum(min(0, v) for v in delta)),
        change=money(sum(delta)),
    )


def summary(orders, *, examples=False):
    completed = [r for r in orders if r["reason"] not in ("cancel", "unresolved")]
    lost = [r for r in completed if r["net"] < 0]
    capped = [r for r in lost if r["target_pts"] is not None]
    stops = [r for r in completed if r["reason"] == "stop"]
    clean = [r for r in stops if r["status"] == "continuous"]
    targets = [r for r in completed if r["reason"] == "target"]
    alt = [r for r in targets if r["alt_net"] is not None]
    result = dict(
        orders=len(orders),
        n=len(completed),
        methods=dict(Counter(r["method"] for r in completed)),
        reasons=dict(Counter(r["reason"] for r in orders)),
        net=money(sum(r["net"] for r in completed)),
        losses=dict(
            n=len(lost),
            cost_only=sum(r["gross"] >= 0 for r in lost),
            green=sum(r["high"] > r["cost"] for r in lost),
            green_before_order=sum(r["high_free"] > r["cost"] for r in lost),
            half_risk=sum(r["high"] >= r["stop_pts"] * USD / 2 for r in lost),
            half_win=(
                sum(r["high"] >= r["forecast_win"] / 2 for r in lost)
                if all(r["forecast_win"] is not None for r in lost)
                else None
            ),
            with_target=len(capped),
            half_target=sum(r["high"] >= r["target_pts"] * USD / 2 for r in capped),
        ),
        stops=dict(
            n=len(stops),
            losing=sum(r["net"] < 0 for r in stops),
            net=money(sum(r["net"] for r in stops)),
            overrun=sum(r["slippage"] < 0 for r in stops),
            overshoot=money(sum(r["overshoot"] for r in stops)),
            wait=money(sum(r["wait"] for r in stops)),
            slippage=money(sum(r["slippage"] for r in stops)),
            status=dict(Counter(r["status"] for r in stops)),
            continuous=dict(
                **paired(clean),
                **{
                    k: sum(r[k] for r in clean)
                    for k in (
                        "revisit",
                        "green",
                        "green_first",
                        "adverse_15",
                        "adverse_20",
                        "later_15",
                        "newly_15",
                    )
                },
                profitable=sum(r["held_net"] > 0 for r in clean),
                losing=sum(r["held_net"] < 0 for r in clean),
                worst=min((r["held_net"] for r in clean), default=None),
            ),
        ),
        targets=dict(
            n=len(targets),
            losing=sum(r["net"] < 0 for r in targets),
            net=money(sum(r["net"] for r in targets)),
            without_target=dict(
                **paired(alt),
                reasons=dict(Counter(r["alt_reason"] for r in targets)),
                lost_winners=sum(r["net"] > 0 and r["alt_net"] < 0 for r in alt),
                resolved_net=money(sum(r["net"] for r in alt)),
                alt_net=money(sum(r["alt_net"] for r in alt)),
            ),
        ),
    )
    if examples:
        selected = {}
        for name, group, field, pick in (
            ("largest_overrun", stops, "slippage", min),
            ("largest_open_gain_lost", lost, "high", max),
            ("worst_wait", clean, "delta", min),
            ("best_wait", clean, "delta", max),
            ("worst_uncapped", alt, "delta", min),
            ("best_uncapped", alt, "delta", max),
        ):
            if group:
                selected[name] = pick(group, key=lambda r: r[field])
        result["examples"] = selected
    return result


def audit(folder, tape):
    policies = (PRIMARY, "first")
    names = ("ledger.csv.gz", "offers.csv.gz", "summary.json")
    hashes = {}
    for file in names:
        with (folder / file).open("rb") as fp:
            hashes[file] = file_digest(fp, "sha256").hexdigest()
    ref = json.loads((folder / names[2]).read_bytes())
    a = pd.read_csv(folder / names[0], float_precision="round_trip")
    a = a[a.policy.isin(policies) & a.scenario.isin(DELAYS)]
    cols = BASIS + "level trigger_mark lo hi atr z_pts".split()
    cols += ["choice"] + ["win_" + name for name in EXITS]
    offers = pd.read_csv(folder / names[1], usecols=cols, float_precision="round_trip")
    a = a.merge(offers, how="left", on=BASIS, validate="m:1")
    choice = np.where(a.policy.eq("first"), "base", a.choice)
    if (
        a.trigger_mark.isna().any()
        or not a.method.eq(choice).all()
        or a.duplicated(["policy", "scenario", "date", "window"]).any()
    ):
        raise ValueError("Missing offer, changed exit or duplicate order")
    stages = {str(year): stage for stage, years in STAGES.items() for year in years}
    rows = {(policy, stage, key): [] for policy in policies for stage in STAGES for key in DELAYS}
    for day, group in a.groupby("date"):
        arr = read(tape / f"{day}.npy")
        t, p = arr[:, 0].astype(int), arr[:, 1]
        for row in group.itertuples(index=False):
            rows[row.policy, stages[day[:4]], row.scenario].append(observe(t, p, row))
    result = dict(
        policy=PRIMARY,
        sources=hashes,
        periods={stage: {} for stage in STAGES},
        first={stage: {} for stage in STAGES},
    )
    for (policy, stage, key), group in rows.items():
        stats = summary(group, examples=True)
        expected = ref["periods"][stage][policy][key]
        if any(stats[k] != expected[k] for k in ("n", "net")):
            raise ValueError("Attribution differs from account totals")
        families = {f: summary([r for r in group if r["family"] == f]) for f in FAMILIES}
        if any(money(sum(s[k] for s in families.values())) != stats[k] for k in ("n", "net")):
            raise ValueError("Setup groups do not reconcile")
        result["first" if policy == "first" else "periods"][stage][key] = dict(
            overall=stats, families=families
        )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=Path("artifacts/model9"))
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    args = cli.parse_args()
    report = audit(args.folder, args.tape)
    (args.folder / "attribution.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
