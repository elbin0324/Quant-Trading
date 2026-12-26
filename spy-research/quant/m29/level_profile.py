"""Read-only diagnostics for Model 29 funded primary trades and stop-side levels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m28 import structure


def trade_rows(stage, case):
    tr = pd.read_csv(stage / "primary" / case / "trades.csv.gz")
    rationale = pd.read_csv(stage / "rationale.csv.gz")
    info = rationale.set_index("order_id").loc[tr.order_id]
    for col in ("day", "date", "t", "side", "risk"):
        np.testing.assert_allclose(tr[col], info[col])
    tr = tr.join(
        rationale.rename(columns={"direction": "focal_direction"})
        .set_index("order_id")
        .drop(columns=list(tr.columns), errors="ignore"),
        on="order_id",
    )
    tr["stage"] = stage.name
    tr["case"] = case
    return tr


def measure(ledger, tape):
    """Preserve exact funded positions and reproduce the visible map for each decision."""
    with np.load(tape, allow_pickle=False) as archive:
        a = {k: archive[k] for k in ("dates", "bars", "valid", *structure.LEVELS)}
    out = []
    for d, rows in ledger.groupby("day"):
        d = int(d)
        if not (rows.date == a["dates"][d]).all():
            raise ValueError("A ledger date differs from the SPY archive")
        # One prior session and the prefix through the last order suffice.
        window = slice(d - 1, d + 1)
        levels = {k: a[k][window] for k in structure.LEVELS}
        valid = a["valid"][window].copy()
        valid[-1, int(rows.t.max()) + 1 :] = False
        timeline = structure.trace(a["dates"][window], a["bars"][window], valid, levels=levels)
        timeline = timeline[timeline["day"] == 1]
        bars = a["bars"][d]
        for row in rows.itertuples():
            t = int(row.t)
            if not np.isclose(bars[t, 3], row.spot, atol=0.00001, rtol=0):
                raise ValueError("Setup mark mismatch")
            x = describe(row, bars, timeline[timeline["t"] <= t])
            x.update(outcomes(row, bars, a["valid"][d], x))
            out.append(dict(index=row.Index, **x))
    return ledger.join(pd.DataFrame(out).set_index("index"))


def describe(row, bars, log):
    """Only use bars through the decision and the prefix of the native level trace."""
    t = int(row.t)
    side = int(row.side)
    anchor = row.support if side == 1 else row.resistance
    o, h, low, c, v = bars[t - 4 : t + 1].T
    shape = side * np.average((c - o) / np.maximum(h - low, 0.01), weights=v)
    prior = row.reaction
    if prior in ("rejection", "hold"):
        focal = "defended"
    elif prior in ("break", "failed retest"):
        focal = "crossed"
    else:
        focal = prior
    if row.score <= row.cost:
        role = "lifted"
    elif row.peer_effect > 0:
        role = "reinforced"
    elif row.peer_effect < 0:
        role = "opposed"
    else:
        role = "absent"
    state = dict(
        peer=role,
        peer_lift=role == "lifted",
        direction="long" if side > 0 else "short",
        clock="early" if t < 119 else "mid" if t < 239 else "late",
        width_30bp="narrow" if row.risk < 0.003 * row.spot else "wide",
        focal=focal,
        focal_shape="idle"
        if focal == "idle"
        else "with"
        if side * row.push > 0
        else "against_or_flat",
        focal_activity="idle" if focal == "idle" else "high" if row.activity >= 1 else "low",
        focal_repeat="idle" if focal == "idle" else "first" if row.tests == 0 else "repeat",
        last_five="with" if shape > 0 else "against_or_flat",
        last_five_body=shape,
        nearest=0.0,
        half_width=0.0,
        distance_R=np.nan,
        owner="none",
        reaction_near="none",
        support_profile="outside",
        favorable_defense="other",
        nearby=False,
    )
    if anchor == 0.0:
        return state
    publications = log[log["action"] == 1]
    entry = publications[np.argmin(np.abs(publications["pivot"] - anchor))]
    level = entry["pivot"]
    if abs(float(np.float32(level)) - anchor) > 0.000001:
        raise ValueError("Could not match stop-side map to setup")
    distance = side * (row.spot - level) / row.risk
    if distance <= 0:
        raise ValueError("Wrong side")
    events = log[(log["anchor_id"] == entry["anchor_id"]) & (log["action"] != 2)]
    current = events[-1]
    status = "idle" if current["action"] == 5 else structure.STATUS[int(current["status"])]
    if status in ("rejection", "hold"):
        label = "defended"
    elif status in ("break", "failed retest"):
        label = "crossed"
    else:
        label = status
    near = distance <= 1.0
    if label == "defended" and near:
        state["favorable_defense"] = "aligned" if current["direction"] == side else "other"
    state.update(
        nearest=float(level),
        half_width=float(entry["width"]),
        owner=structure.SOURCE[int(entry["source"])],
        reaction_near=status,
        distance_R=distance,
        nearby=near,
        support_profile=label if near else "outside",
    )
    return state


def outcomes(row, bars, valid, setup):
    """Use only after descriptive labels have been fixed. These never generate signals."""
    initial = row.risk * row.qty
    net = row.net / initial
    after = slice(row.entry_t, row.entry_t + 15)
    result = dict(
        gross_R=row.gross / initial,
        cost_R=(row.fees + row.friction) / initial,
        net_R=net,
        stop=float(row.reason == "stop"),
        big_win=float(net > 2),
        tail_R=net if net > 2 else 0.0,
        hold_minutes=row.exit_t - row.entry_t,
        move_15R=np.nan,
        breach_15=np.nan,
    )
    if after.stop <= 390 and valid[after].all():
        prices = bars[after, 3]
        result["move_15R"] = row.side * (prices[-1] - row.entry) / row.risk
        if setup["nearby"]:
            dist = row.side * (prices - setup["nearest"])
            result["breach_15"] = float((dist < -setup["half_width"]).any())
    return result


MEASURES = [
    "gross_R",
    "cost_R",
    "net_R",
    "net",
    "stop",
    "big_win",
    "tail_R",
    "hold_minutes",
    "move_15R",
    "breach_15",
]
MARKET = ["direction", "clock", "width_30bp"]
GROUPS = [
    "direction",
    "clock",
    "width_30bp",
    "peer",
    "focal",
    "focal_shape",
    "focal_activity",
    "focal_repeat",
    "last_five",
    "support_profile",
    "nearby",
]


def summary(rows):
    return {
        "n": len(rows),
        "total_net": round(float(rows.net.sum()), 2),
        "valid_15": int(rows.move_15R.notna().sum()),
        "near_15": int(rows.breach_15.notna().sum()),
        **{k: None if pd.isna(v) else round(float(v), 5) for k, v in rows[MEASURES].mean().items()},
    }


def standardize(a, b, keys):
    """Compare prior outcomes at the recent mix, restricting to common strata."""
    values = ["net_R", "gross_R", "net", "stop", "big_win", "tail_R"]
    cells = []
    for z in [a, b]:
        table = z.groupby(keys, observed=True)[values]
        cells.append(table.mean().assign(n=table.size()))
    u, v = cells
    shared = u.index.intersection(v.index)
    u, v = u.loc[shared], v.loc[shared]
    up = u.n / u.n.sum()
    vp = v.n / v.n.sum()
    result = dict(
        cells=len(u),
        old_n=int(u.n.sum()),
        new_n=int(v.n.sum()),
        old_coverage=round(float(u.n.sum() / len(a)), 4),
        new_coverage=round(float(v.n.sum() / len(b)), 4),
    )
    for key in values:
        old = u[key] @ up
        new = v[key] @ vp
        fixed = u[key] @ vp
        result[key] = {
            k: round(float(x), 6)
            for k, x in dict(
                old=old,
                new=new,
                old_at_new_mix=fixed,
                mix=fixed - old,
                conditional=new - fixed,
                gap=new - old,
            ).items()
        }
    return result


def monthly_sample(data, rng):
    months = data.groupby(data.date // 100).net_R.agg(["sum", "count"])
    n = len(months)
    ix = rng.integers(n, size=(20000, (n + 2) // 3, 1))
    ix = (ix + np.arange(3)).reshape(len(ix), -1)[:, :n] % n
    return months["sum"].to_numpy()[ix].sum(axis=1) / months["count"].to_numpy()[ix].sum(axis=1)


def diagnose(df):
    result = {}
    for case, rows in df.groupby("case"):
        windows = {k: x for k, x in rows.groupby("stage")}
        old = windows["validation"]
        new = windows["recent"]
        rng = np.random.default_rng(290430)
        draws = monthly_sample(new, rng) - monthly_sample(old, rng)
        checks = {key: [key] for key in GROUPS}
        checks.update(
            market=MARKET,
            market_and_support=MARKET + ["support_profile"],
            market_and_peer=MARKET + ["peer_lift"],
            profile=MARKET + ["nearby", "peer_lift", "last_five"],
        )
        result[case] = dict(
            samples={k: summary(z) for k, z in windows.items()},
            yearly={str(y): summary(z) for y, z in rows.groupby(rows.date // 10000)},
            net_R_gap_interval=np.percentile(draws, [2.5, 97.5]).round(5).tolist(),
            groups={
                key: {
                    str(label): {k: summary(g) for k, g in z.groupby("stage")}
                    for label, z in rows.groupby(key)
                }
                for key in GROUPS
            },
            standardized={n: standardize(old, new, keys) for n, keys in checks.items()},
        )
    return result


def main(folder, tape, out):
    ledger = pd.concat(
        [
            trade_rows(folder / stage, case)
            for stage in ("pilot", "validation", "recent")
            for case in ("normal", "stress")
        ],
        ignore_index=True,
    )
    df = measure(ledger, tape)
    fields = [
        "stage",
        "case",
        "date",
        "day",
        "t",
        "order_id",
        "side",
        "risk",
        "qty",
        "entry",
        "exit_t",
        "reason",
        "score",
        "cost",
        "peer_effect",
        "adjusted",
        "support",
        "resistance",
        "level",
        "pivot",
        "reaction",
        "direction",
        "clock",
        "width_30bp",
        "peer",
        "focal",
        "focal_shape",
        "focal_activity",
        "focal_repeat",
        "last_five",
        "last_five_body",
        "nearest",
        "half_width",
        "distance_R",
        "owner",
        "reaction_near",
        "support_profile",
        "nearby",
        *MEASURES,
    ]
    df[fields].to_csv(
        out / "level_profile.csv.gz",
        index=False,
        float_format="%.9g",
        compression={"method": "gzip", "mtime": 0},
    )
    (out / "level_profile.json").write_text(
        json.dumps(diagnose(df), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("tape", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    main(args.folder, args.tape, args.out)
