"""Self-contained V14 research review, including the first unpriceable position."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m14_account as a
from quant import m14_features as feat
from tools.m14_study import OUT, dump, manifest, read

GROUPS = [
    ("Intercept", ["const"]),
    ("Time of day", [*feat.CLOCK, "f_short_day"]),
    ("Prior range & gap", ["f_prior_return", "f_location", "f_gap"]),
    ("Session drift", ["f_night", "f_open_night", "f_cash", "f_twap", "f_hour"]),
    ("Peers & volatility", ["f_breadth", "f_volatility"]),
    ("Level & reaction", list(feat.EVENTS)),
]


def get(name):
    return json.loads((OUT / (name + ".json")).read_text())


def effects(offers, fits):
    """Reconcile the signed forecast with all input groups before rounding."""
    groups = [c for _, cols in GROUPS for c in cols]
    values = np.zeros((len(offers), len(GROUPS)))
    for year, block in offers.groupby(offers.date.str[:4]):
        fit = fits[year]
        if sorted(fit["features"]) != sorted(groups):
            raise ValueError("Feature partition is incomplete")
        coef = pd.Series(fit["coef"], index=fit["features"])
        z = block.assign(const=1.0)
        for j, (_, cols) in enumerate(GROUPS):
            values[block.index, j] = (z[cols] @ coef[cols]) * 5 * block.pts
    expected = offers.signed_r * 5 * offers.pts
    np.testing.assert_allclose(values.sum(axis=1), expected, atol=1e-10, rtol=0)
    return values


def policy_block(rows, days, stats, events, blocking, explanations, field):
    groups = [[] for _ in days]
    indexes = {d: i for i, d in enumerate(days)}
    for r in rows.itertuples(index=False):
        key = tuple(getattr(r, k) for k in a.ID)
        e = events[key]
        prefix = a.SCENARIOS[r.scenario][0]
        opposite = "short" if r.side == 1 else "long"
        other_net = getattr(e, f"{prefix}_{opposite}_net")
        other_reason = getattr(e, f"{prefix}_{opposite}_reason")
        if getattr(e, prefix + "_entry_s") != r.entry_s and r.reason not in (
            "cancel",
            "unresolved",
        ):
            raise ValueError("Other side has a different start")
        forecast = 5 * r.pts * r.side * getattr(e, field) - a.BASE
        # Show the primary model's additive breakdown where that model supplied the score.
        effects = (
            [round(v * r.side, 6) for v in explanations[e.Index].tolist()]
            if field == "signed_r"
            else None
        )
        groups[indexes[r.date]].append(
            [
                r.trigger,
                r.side,
                e.kind,
                e.level,
                r.pts,
                None if pd.isna(r.entry_s) else int(r.entry_s),
                None if pd.isna(r.entry) else r.entry,
                None if pd.isna(r.exit) else int(r.exit_s),
                None if pd.isna(r.exit) else r.exit,
                r.reason,
                None if r.reason in ("cancel", "unresolved") else round(100 * r.net),
                int(e.x_level_count),
                round(2**e.x_volume_surge, 2) if e.x_volume_ok else None,
                forecast,
                int(e.rule == r.side),
                effects,
                e.band,
                round(np.expm1(e.x_history_tests)),
                int(e.trigger - e.visit_s),
                round(100 * r.risk),
                None if pd.isna(other_net) or other_reason == "cancel" else round(100 * other_net),
                other_reason,
                5 * r.pts * r.side * e.market_r - a.BASE,
                5 * r.pts * r.side * e.signed_r - a.BASE,
            ]
        )
    series = []
    cash = 3000000
    for day, attempts in zip(days, groups, strict=True):
        closed = [t for t in attempts if t[10] is not None]
        net = sum(t[10] for t in closed)
        cash += net
        series.append([len(closed), cash, net, *blocking[day], attempts])
    if (
        cash != round(stats["ending"] * 100)
        or sum(g[0] for g in series) != stats["n"]
        or sum(len(g[7]) for g in series) != stats["attempts"]
    ):
        raise ArithmeticError("Report disagrees with account")
    return dict(stats=stats, series=series, prefix=a.settled_prefix(rows))


def payload():
    summary = get("summary")
    days = summary["days"]
    ledger, daily, offers = read("ledger"), read("daily"), read("offers")
    scores = read("options")
    offers = offers.merge(scores[a.ID + ["options_r"]], on=a.ID, how="left", validate="1:1")
    events = {tuple(getattr(r, k) for k in a.ID): r for r in offers.itertuples()}
    explanations = effects(offers, get("fits"))
    sources = daily.drop_duplicates("date").set_index("date").loc[days]
    data = dict(
        days=days,
        coverage=sources.coverage.tolist(),
        eligible=sources.eligible.tolist(),
        models={},
        exits=get("exits"),
        seconds=get("seconds"),
        signal=get("challenge")["normal"]["all"]["fills"],
        effects=[k for k, _ in GROUPS],
        resolution=get("resolution"),
        v13=summary["v13"],
    )
    for p in a.POLICIES:
        dest = data["models"][p] = {}
        field = a.SIGNALS.get(p, "signed_r")
        for s in a.SCENARIOS:
            rows = ledger[(ledger.policy == p) & (ledger.scenario == s)]
            log = daily[(daily.policy == p) & (daily.scenario == s)]
            blocked = {
                r.date: [r.occupied, r.loss_budget, r.floor, r.halt] for r in log.itertuples()
            }
            dest[s] = policy_block(
                rows, days, summary["accounts"][p][s], events, blocked, explanations, field
            )
            actual = [g[1] for g in dest[s]["series"]]
            if not np.array_equal(
                np.rint(log.set_index("date").loc[days, "equity"].to_numpy() * 100), actual
            ):
                raise ValueError("Inconsistent daily balances")
    for variant in ["options", "reaction"]:
        source = get(variant)["accounts"]
        panel = offers
        field = variant + "_r"
        if variant == "reaction":
            scores = read(variant)
            panel = offers.merge(scores[a.ID + [field]], on=a.ID, how="left", validate="1:1")
            panel[field] = panel.rule * panel[field].clip(lower=0)
            events = {tuple(getattr(r, k) for k in a.ID): r for r in panel.itertuples()}
        _, side, _ = a.decision(panel[field], panel.pts)
        q = panel.assign(signed_r=panel[field], v14_side=side)
        if not np.array_equal(q.v14_side, scores.side):
            raise ValueError("Approval mismatch")
        dest = data["models"][variant] = {}
        actual = read(variant + "-ledger")
        for s in a.SCENARIOS:
            log = []
            rows = a.route(q, "model", s, log=log)
            ref = actual.loc[actual.scenario == s].reset_index(drop=True)
            pd.testing.assert_frame_equal(
                rows.drop(columns="policy"),
                ref.drop(columns="policy"),
                check_dtype=False,
                check_exact=True,
            )
            blocks = defaultdict(Counter)
            for r in log:
                blocks[r["date"]][r["status"]] += 1
            blocked = {
                d: [blocks[d][k] for k in ["occupied", "loss_budget", "floor", "halt"]]
                for d in days
            }
            dest[s] = policy_block(rows, days, source[s], events, blocked, explanations, field)
    return data


def render():
    data = payload()
    dump(
        OUT / "settled.json",
        {
            p: {s: b["prefix"] for s, b in scenarios.items()}
            for p, scenarios in data["models"].items()
        },
    )
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path("quant/m14_report.html").read_text()
    if template.count("__DATA__") != 1:
        raise ValueError("Template slot missing")
    (OUT / "report.html").write_text(template.replace("__DATA__", encoded))
    manifest()


if __name__ == "__main__":
    render()
