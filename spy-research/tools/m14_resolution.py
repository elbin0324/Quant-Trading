"""Post-study sensitivity for unpriced exits after an ES feed freeze.

This values already identified missing outcomes. It is not a live rule for
choosing between data sources. The primary ledger remains unchanged.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m14_account as account
from quant.m2_sim import USD
from quant.m4_account import fills, stats
from quant.m5_exits import STALE, _last_move, end
from quant.m5_panel import dump
from quant.m12_account import ID, SCENARIOS
from quant.m12_execution import DELAYS, _tape
from quant.m13_account import activity
from quant.m13_execution import HOLD
from quant.m14_execution import NAMES

OUT = Path("artifacts/model14")
KEY = [*ID, "scenario", "side"]


def evidence(order, raw, bars):
    """Summarize the original price freeze and a separate archive of ES bars."""
    t, p = _tape(raw)
    entry = int(order.entry_s)
    i = int(t.searchsorted(entry))
    if i == len(t) or t[i] != entry or p[i] != order.entry:
        raise ValueError("Entry disagrees with sampled mark")
    moved = _last_move(order.date, t, p, i)
    for j in range(i + 1, len(t)):
        if t[j] - moved >= STALE:
            break
        if p[j] != p[j - 1]:
            moved = int(t[j])
    else:
        raise ValueError("No observed freeze")
    if (p[j:] != p[j - 1]).any():
        raise ValueError("Freeze followed by usable mark")
    if moved < entry:
        raise ValueError("No changed price observed after entry")
    stale = int(t[j])
    delay = DELAYS[SCENARIOS[order.scenario][0]]
    close_s = (stale + delay + 59) // 60 * 60
    m = entry // 60
    b = bars[(bars[:, 0] >= m) & (bars[:, 0] < close_s // 60)]
    if (
        close_s > min(order.trigger + HOLD, end(order.date, order.trigger) - 30)
        or not np.array_equal(b[:, 0], np.arange(m, close_s // 60))
        or not np.isfinite(b).all()
        or (b[:, 1:] <= 0).any()
        or (b[:, 1:5] % 0.25).any()
        or (b[:, 2] < np.maximum(b[:, 1], b[:, 4])).any()
        or (b[:, 3] > np.minimum(b[:, 1], b[:, 4])).any()
        or not b[0, 3] <= order.entry <= b[0, 2]
    ):
        raise ValueError("Incompatible minute coverage")
    # Compare timestamps up to the last actual price change. The subsequent
    # repeated stale marks would mechanically widen the discrepancy.
    stop = int(t.searchsorted(moved, side="right"))
    minute = t[i:stop] // 60 - m
    price = p[i:stop]
    outside = np.maximum(0, np.maximum(price - b[minute, 2], b[minute, 3] - price))
    return dict(
        **{k: getattr(order, k) for k in KEY},
        last_change_s=moved,
        stale_s=stale,
        close_s=close_s,
        marks=len(price),
        outside=int((outside > 0).sum()),
        discrepancy=float(outside.max()),
        bars=len(b),
        minimum=float(b[:, 3].min()),
        maximum=float(b[:, 2].max()),
        low=float(b[-1, 3]),
        high=float(b[-1, 2]),
        close=float(b[-1, 4]),
    )


def collect(ledger, data):
    missing = ledger.loc[ledger.reason.eq("unresolved")].drop_duplicates(KEY)
    records = []
    for day, group in missing.groupby("date"):
        raw = np.load(data / "m2" / (day + ".npy"), allow_pickle=False)
        bars = np.load(data / "m3bars" / (day + ".npy"), allow_pickle=False)
        records.extend(evidence(r, raw, bars) for r in group.itertuples(index=False))
    return records


def _check(row):
    """Require every minute including both partial endpoints to clear the stop."""
    stop = row.entry - row.side * row.pts
    delay = DELAYS[SCENARIOS[row.scenario][0]]
    if (
        not row.entry_s <= row.last_change_s <= row.stale_s - STALE
        or not row.stale_s + delay <= row.close_s < row.stale_s + delay + 60
        or row.close_s % 60
        or row.close_s > min(row.trigger + HOLD, end(row.date, row.trigger) - 30)
        or row.bars != row.close_s // 60 - row.entry_s // 60
        or not row.minimum <= row.low <= row.close <= row.high <= row.maximum
        or not row.minimum <= row.entry <= row.maximum
        or (row.minimum <= stop if row.side == 1 else row.maximum >= stop)
    ):
        raise ValueError("Minute exit unsupported or stop could already have triggered")


def replay(offers, orders, evidence_rows, days, scenario, value):
    """Re-run the whole primary account. A replacement exit still locks its session."""
    prefix, cents = SCENARIOS[scenario]
    q = offers.copy()
    corrected = []
    for row in evidence_rows.itertuples(index=False):
        price = getattr(row, value)
        gross = USD * row.side * (price - row.entry)
        net = round(gross - cents / 100, 2)
        idx = q.date.eq(row.date)
        for key in ID[1:]:
            idx &= q[key].eq(getattr(row, key))
        root = f"{prefix}_{NAMES[row.side]}_"
        if (
            idx.sum() != 1
            or q.loc[idx, root + "reason"].item() != "unresolved"
            or q.loc[idx, prefix + "_entry"].item() != row.entry
            or pd.notna(q.loc[idx, root + "stop_s"].item())
        ):
            raise ValueError("Inconsistent missing price")
        for key, amount in dict(
            reason="gap", exit_s=row.close_s, exit=price, gross=gross, net=net
        ).items():
            q.loc[idx, root + key] = amount
        corrected.append(dict(date=row.date, trigger=row.trigger, price=price, net=net))
    new = account.route(q, "model", scenario)
    # The minute archive cannot establish intratrade peak order. Settlement
    # statistics exclude the marked drawdown and use only realized dollars.
    result = stats(new, days)
    result["activity"] = activity(new, days)
    ref = fills(orders)
    old_index = pd.MultiIndex.from_frame(orders[ID])
    new_index = pd.MultiIndex.from_frame(new[ID])
    effect = round(result["net"] - float(ref.net.sum()), 2)
    return result, dict(
        corrected=corrected,
        submitted_added=len(new_index.difference(old_index)),
        submitted_omitted=len(old_index.difference(new_index)),
        net_change=effect,
        routing_change=round(effect - sum(r["net"] for r in corrected), 2),
    )


def study(offers, ledger, records, days):
    missing = ledger.loc[ledger.reason.eq("unresolved")]
    match = missing.drop(columns=["low", "high"]).merge(
        pd.DataFrame(records) if records else pd.DataFrame(columns=KEY),
        on=KEY,
        how="left",
        validate="m:1",
    )
    if len(records) != len(missing.drop_duplicates(KEY)):
        raise ValueError("Missing or duplicate evidence")
    for row in match.itertuples(index=False):
        _check(row)
    result = dict(
        evidence=records,
        unresolved_orders=len(missing),
        decisions=len(missing.drop_duplicates(ID)),
        policies=sorted(missing.policy.unique()),
        accounts={},
        impact={},
        endpoints={},
    )
    for scenario in SCENARIOS:
        orders = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
        rows = match.loc[match.policy.eq("model") & match.scenario.eq(scenario)]
        summary, effect = replay(offers, orders, rows, days, scenario, "close")
        result["accounts"][scenario] = summary
        result["impact"][scenario] = effect
        result["endpoints"][scenario] = {}
        for field in ("low", "high"):
            alt, impact = replay(offers, orders, rows, days, scenario, field)
            result["endpoints"][scenario][field] = dict(net=alt["net"], **impact)
    return result


def write(root=OUT, *, rebuild=False, data=Path("data")):
    path = root / "resolution.json"
    ledger = pd.read_csv(root / "ledger.csv.gz", float_precision="round_trip")
    offers = pd.read_csv(root / "offers.csv.gz", float_precision="round_trip")
    days = json.loads((root / "summary.json").read_text())["days"]
    records = collect(ledger, data) if rebuild else json.loads(path.read_text())["evidence"]
    result = study(offers, ledger, records, days)
    dump(path, result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=OUT)
    cli.add_argument("--data", type=Path, default=Path("data"))
    cli.add_argument("--rebuild", action="store_true")
    args = cli.parse_args()
    print(json.dumps(write(args.root, rebuild=args.rebuild, data=args.data)["impact"]))
