"""Separate execution costs, delays and account routing on the public boosted V12 orders."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m5_panel import dump

OUT = Path("artifacts/model12")
KEY = ["date", "s", "d", "stage", "trigger"]
PRICE = ["entry_s", "entry", "exit_s", "exit", "reason", "gross", "net"]
TERMS = {"normal": ("n", 372), "both": ("z", 622)}


def _reprice(ledger, offers):
    """Use the union of dispatched keys, with each side fixed by the boosted ledger."""
    chosen = ledger.loc[ledger.policy.eq("v12")]
    if (
        not chosen.scenario.isin(TERMS).all()
        or not chosen.side.isin([-1, 1]).all()
        or chosen.duplicated(["scenario", *KEY]).any()
    ):
        raise ValueError("Expected unique ordinary and stressed V12 decisions")
    keys = chosen[KEY + ["side"]].drop_duplicates()
    rows = keys.merge(offers, on=KEY, how="left", validate="1:1").sort_values(KEY)
    out = rows[KEY + ["side"]].copy()
    for scenario, (prefix, fee) in TERMS.items():
        orders = chosen[chosen.scenario.eq(scenario)].set_index(KEY)
        recorded = orders.reindex(pd.MultiIndex.from_frame(rows[KEY])).set_axis(rows.index)
        selected = out[scenario] = recorded.side.notna()
        for field in PRICE:
            name = prefix + "_" + field
            if field in ("entry", "entry_s"):
                out[name] = rows[name]
            else:
                out[name] = np.where(
                    rows.side.eq(1), rows[f"{prefix}_long_{field}"], rows[f"{prefix}_short_{field}"]
                )
            if field != "reason" and out[name].dtype == object:
                out[name] = out[name].astype(float)
            actual, stored = recorded.loc[selected, field], out.loc[selected, name]
            if not (actual.eq(stored) | (actual.isna() & stored.isna())).all():
                raise ValueError(f"Ledger does not match saved {name}")
        if not out[prefix + "_reason"].isin(["time", "stop", "gap", "cancel"]).all():
            raise ValueError("Missing or unresolved path prevents exact comparison")
        filled = out[prefix + "_reason"].ne("cancel")
        gross = out[prefix + "_gross"]
        implied = np.where(
            filled, 5 * rows.side * (out[prefix + "_exit"] - out[prefix + "_entry"]), 0
        )
        if not np.array_equal(gross, implied):
            raise ValueError("Gross does not match signed price change")
        if not np.array_equal(recorded.cost[selected], filled[selected] * fee / 100):
            raise ValueError("Incorrect cost in ledger")
        out[prefix + "_filled"] = filled
        out[prefix + "_cents"] = np.rint(gross * 100).astype(int)
        out[scenario + "_net"] = out[prefix + "_cents"] - fee * filled
        if not np.array_equal(out[scenario + "_net"] / 100, out[prefix + "_net"]):
            raise ValueError("Net does not reconcile")
    out["cost_only"] = out.n_cents - TERMS["both"][1] * out.n_filled
    out["delay_only"] = out.z_cents - TERMS["normal"][1] * out.z_filled
    paired = out.n_filled & out.z_filled
    out["entry_change"] = np.where(paired, 500 * rows.side * (out.n_entry - out.z_entry), 0)
    out["exit_change"] = np.where(paired, 500 * rows.side * (out.z_exit - out.n_exit), 0)
    out["delta"] = out.both_net - out.normal_net
    return out


def _effects(rows):
    """Attribute the signed gross terms on paired fills and account for changed fills."""
    gross = rows.z_cents.sum() - rows.n_cents.sum()
    entry, exit_ = rows.entry_change.sum(), rows.exit_change.sum()
    return dict(
        orders=len(rows),
        entry_price=float(entry) / 100,
        exit_price=float(exit_) / 100,
        changed_fill_gross=float(gross - entry - exit_) / 100,
        fees=int(rows.delta.sum() - gross) / 100,
        total=int(rows.delta.sum()) / 100,
    )


def _examples(rows):
    cols = KEY + ["side"] + [p + "_" + k for p in ("n", "z") for k in PRICE]
    frame = rows[cols].assign(change=rows.delta / 100)
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def study(ledger, offers):
    """Reprice fixed ordinary dispatches, then account for changed admissions."""
    rows = _reprice(ledger, offers)
    fixed = rows[rows.normal]
    dropped = rows[rows.normal & ~rows.both]
    added = rows[rows.both & ~rows.normal]
    shared = rows[rows.normal & rows.both]
    base = int(fixed.normal_net.sum())
    cost, delay, both = (int(fixed[k].sum()) for k in ("cost_only", "delay_only", "both_net"))
    stress = int(rows.both_net[rows.both].sum())
    routing = int(added.both_net.sum() - dropped.both_net.sum())
    if (
        stress != both + routing
        or stress - base != shared.delta.sum() + added.both_net.sum() - dropped.normal_net.sum()
    ):
        raise ArithmeticError("Stress change does not reconcile")
    return dict(
        fixed=dict(
            orders=len(fixed),
            ordinary=base / 100,
            cost_only=cost / 100,
            delay_only=delay / 100,
            both=both / 100,
            cost_change=(cost - base) / 100,
            delay_change=(delay - base) / 100,
            interaction=(both - cost - delay + base) / 100,
        ),
        fixed_effects=_effects(fixed),
        transitions={
            f"{a}_to_{b}": _effects(group)
            for (a, b), group in fixed.groupby(["n_reason", "z_reason"])
        },
        largest_declines=_examples(fixed[fixed.delta < 0].nsmallest(3, "delta")),
        largest_gains=_examples(fixed[fixed.delta > 0].nlargest(3, "delta")),
        routing=dict(
            shared=_effects(shared),
            ordinary_only=_examples(dropped),
            stress_only=_examples(added),
            stress_net_dropped=int(dropped.both_net.sum()) / 100,
            stress_net_added=int(added.both_net.sum()) / 100,
            change=routing / 100,
        ),
        actual=dict(
            ordinary_orders=len(fixed),
            stress_orders=int(rows.both.sum()),
            ordinary=base / 100,
            stress=stress / 100,
            change=(stress - base) / 100,
        ),
    )


if __name__ == "__main__":
    labels = KEY + [f"{p}_{k}" for p in ("n", "z") for k in ("entry", "entry_s")]
    labels.extend(
        f"{p}_{side}_{k}" for p in ("n", "z") for side in ("long", "short") for k in PRICE[2:]
    )
    ledger = pd.read_csv(OUT / "boost-ledger.csv.gz")
    offers = pd.read_csv(OUT / "offers.csv.gz", usecols=labels)
    dump(OUT / "stress.json", study(ledger, offers))
