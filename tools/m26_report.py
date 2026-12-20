"""Build the local V21–26 dashboard from audited book and path artifacts."""

import json
from pathlib import Path

import pandas as pd

from quant.m21_traces import readback
from tools.m17_report import manifest
from tools.m21_audit import load, manifests
from tools.m21_study import KEY, evaluated, read
from tools.m25_study import DAYS
from tools.m25_study import NIGHT as HOME

PRIMARY = "full_dynamic"
BOOKS = {
    26: {
        "": {
            "full_static": "NQ selling + time exit",
            "base_static": "ES decline + time exit",
            "full_dynamic": "NQ selling + trail",
        },
        "long_": {"full_static": "Always long + time exit"},
    },
    25: {
        "": {
            "full_static": "Pressure + time exit",
            "base_static": "Cash hours + time exit",
            "full_dynamic": "Pressure + trail",
        },
        "long_": {"full_static": "Always long + time exit"},
    },
    21: {
        "": {
            PRIMARY: "Memory + learned exit",
            "full_static": "Memory + fixed",
            "full_trail": "Memory + trail",
            "base_dynamic": "No memory + learned exit",
            "base_static": "No memory + fixed",
        }
    },
    22: {
        "": {
            PRIMARY: "Market · 30 min",
            "base_dynamic": "Core · 30 min",
            "base_static": "Core · 30 min fixed",
        },
        "short_": {
            PRIMARY: "Market · 10 min",
            "base_dynamic": "Core · 10 min",
            "base_static": "Core · 10 min fixed",
        },
    },
    23: {
        "": {
            PRIMARY: "Response + trail",
            "full_static": "Response + fixed",
            "base_dynamic": "ML veto + trail",
            "base_static": "ML veto + fixed",
        },
        "mirror_": {PRIMARY: "Opposite + trail"},
    },
    24: {
        "": {PRIMARY: "ML review + trail", "full_static": "Fixed stop & target"},
        "hold_": {PRIMARY: "No review + trail"},
        "flat_": {PRIMARY: "Always exit at review"},
    },
}
TRADE_FIELDS = "date s side qty r entry_s entry runner trigger_s due_s touch_s exit_s exit reason early_qty early_exit_s early_exit early_reason net_cents".split()
SUMMARY = "approvals routing n active one_to_three contracts net_cents gross_cents cost_cents ending_cents worst_marked_day_cents marked_drawdown_cents worst_trade_cents over_reserve gaps qty".split()


def policies(model, prefix):
    available = BOOKS[model][prefix].copy()
    if not prefix and model != 22:
        for size in (120, 240):
            for key, name in (("fixed", "Fixed"), ("runner", "Managed"), ("split", "Scale out")):
                if model >= 25 and key == "fixed":
                    name = "Time exit"
                available["full_" + key + str(size)] = f"{name} · up to 3 · ${size}"
    return available


def cases(ledger):
    # First occurrence by reason and sign, plus the first genuine partial target.
    clean = ledger[(ledger.status == "sent") & ledger.gap.eq(0)].copy()
    if clean.empty:
        return clean
    clean["positive"] = clean.net_cents.gt(0)
    split = clean[(clean.early_reason == "target") & (clean.early_exit_s < clean.exit_s)]
    examples = pd.concat(
        [split.head(1), clean.drop_duplicates(["reason", "positive"])]
    ).drop_duplicates(KEY)
    return examples


def one_book(ledger, daily, overall, metadata, needed):
    if not overall["complete"] or daily.date.tolist() != DAYS:
        raise ValueError("Missing calendar or unpriced account")
    entries = ledger[ledger.status == "sent"]
    if len(entries) != overall["n"] or int(entries.net_cents.sum()) != overall["net_cents"]:
        raise ValueError("Account differs from ledger")
    out = {key: overall[key] for key in SUMMARY}
    out["annual"] = [
        [
            str(year),
            int(group.n.sum()),
            int(group.net_cents.sum()),
            int(group.balance_cents.iloc[-1]),
        ]
        for year, group in daily.groupby(daily.date.str[:4])
    ]
    out["changes"] = [[i, int(v)] for i, v in enumerate(daily.net_cents) if v]
    out["why"] = [
        [str(name), len(rows), int(rows.net_cents.sum())]
        for name, rows in entries.groupby("reason")
    ]
    out["won"] = int(entries.net_cents.gt(0).sum())
    out["partial"] = int(entries.early_reason.eq("target").sum())
    out["first_block"] = next(iter(ledger.loc[ledger.status.eq("floor"), "date"]), None)
    out["cases"] = []
    for row in cases(ledger).itertuples():
        key = (row.date, row.s)
        event = metadata[key]
        item = {
            k: (None if pd.isna(v) else v if isinstance(v, str) else int(v))
            for k in TRADE_FIELDS
            for v in [getattr(row, k)]
        }
        item.update(
            mark=event.mark,
            level=int(event.level_tick)
            if hasattr(event, "level_tick")
            else event.prev_mark
            if hasattr(event, "prev_mark")
            else round(event.level * 4),
            ref=("Opening" if event.kind == "open" else "Pre-open")
            + (" high" if event.d > 0 else " low")
            if hasattr(event, "kind")
            else "Previous close"
            if hasattr(event, "prev_mark")
            else f"Swing · visit {event.ordinal}",
            breach=getattr(event, "sweep_s", None),
        )
        if hasattr(event, "prev_mark") and row.policy == "base_static":
            item.update(level=event.open_mark, ref="Near 09:30")
        if hasattr(event, "nq_delta"):
            item.update(
                level=event.prev_mark - event.open_mark, ref="Prior ES change", delta=event.nq_delta
            )
        needed[key] = max(
            needed.get(key, 0), max(item["exit_s"], item["early_exit_s"] or 0) - row.s
        )
        out["cases"].append(item)
    return out


def database(root):
    result = {"days": DAYS, "models": {}}
    for v in BOOKS:
        home = root / f"model{v}"
        if v != 26:
            manifests(home)
        events = evaluated(root / "model21" if v == 22 else home, "events")
        stats = load(home, "stats")
        metadata = {(r.date, r.s): r for r in events.itertuples()}
        model = result["models"][v] = {
            "books": {},
            "traces": {},
            "events": len(events),
            "lower": {},
        }
        for lag, comp in stats["primary"]["comparisons"]["cash"].items():
            model["lower"][lag] = comp["simultaneous_lower"]
        if v in (23, 24, 25):
            model["windows"] = load(root / "model25", f"windows{v}")["policies"]
        reviews = {}
        if v == 24:
            a = read(home, "actions").merge(
                evaluated(home, "reviews"), on=["date", "s", "delay", "eligible"], validate="1:1"
            )
            reviews = {
                (r.date, r.s, r.delay): (int(r.review_s), round(float(r.predicted_gain), 4))
                for r in a[a.eligible].itertuples()
            }
        for prefix in BOOKS[v]:
            panel = read(home, prefix + "daily")
            ledger = read(home, prefix + "ledger")
            accounts = load(home, prefix + "accounts")["policies"]
            needed = {}
            for policy, label in policies(v, prefix).items():
                data = model["books"][prefix + policy] = {"name": label}
                for d in (6, 12):
                    led = ledger[(ledger.policy == policy) & (ledger.scenario == d)]
                    daily = panel[(panel.policy == policy) & (panel.scenario == d)]
                    data[d] = one_book(led, daily, accounts[policy][str(d)], metadata, needed)
                    if prefix == "long_":
                        for example in data[d]["cases"]:
                            example["ref"] = (
                                "Prior close · context" if v == 25 else "Prior ES change"
                            )
                    if v == 24 and not prefix and "fixed" not in policy and "static" not in policy:
                        for case in data[d]["cases"]:
                            case["decision"] = reviews.get((case["date"], case["s"], d))
            traces = "short_" if prefix == "short_" else ""
            for day, s, dt, dp in readback(home / (traces + "traces.json.gz")):
                if (day, s) in needed:
                    key = f"{day}/{s}"
                    end = needed.pop((day, s))
                    points = [[a, b] for a, b in zip(dt, dp, strict=True) if -90 <= a <= end]
                    if key not in model["traces"] or len(points) > len(model["traces"][key]):
                        model["traces"][key] = points
            if needed:
                raise ValueError("Example missing trace")
    return result


def render(home=HOME):
    template = Path(__file__).resolve().parents[1] / "quant/m26_report.html"
    body = json.dumps(database(home.parent), allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return template.read_text().replace("__RESEARCH_DATA__", body)


if __name__ == "__main__":
    (HOME / "report.html").write_text(render())
    manifest(HOME)
