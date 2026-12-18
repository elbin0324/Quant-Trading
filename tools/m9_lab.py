"""Export paired exit decisions and separately routed daily curves for the exit explorer."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m4_account import daily_pnl, fills
from quant.m5_panel import dump
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m6c_verify import CALENDAR
from quant.m9_account import paired, route
from quant.m9_exit import EXITS
from tools import m9_bridge as bridge
from tools.m8_risk import risk_stats
from tools.m9_paths import load_paths
from tools.m9_study import OUT, PAIR, check, table

STATS = "n net gross cost hit hold frequency active sessions coverage drawdown marked_drawdown worst_trade risk_overruns session_breaches net_without_best_two unresolved".split()


def compare(q, original, variants, accounts, days, fee, context):
    a = fills(original)
    outcomes = {}
    for method, r in accounts.items():
        ref = variants[method].loc[a.index]
        if not ref[["side", "entry_s", "entry"]].equals(a[["side", "entry_s", "entry"]]):
            raise ValueError("Fixed-entry identity")
        fixed = None if ref.net.isna().any() else round(float(ref.net.sum()), 2)
        totals = risk_stats(r, days, 120)
        curve = daily_pnl(r, days).cumsum()
        outcomes[method] = dict(
            **{k: totals[k] for k in STATS},
            fixed=fixed,
            changed=paired(r, original, days),
            curve=np.rint(100 * curve).astype(int).tolist(),
        )
    rows = []
    slices = {k: v.loc[a.index].itertuples() for k, v in variants.items()}
    selected = q.loc[a.index]
    for v, r in zip(selected.itertuples(), a.itertuples(), strict=True):
        row = []
        for key in EXITS:
            x = next(slices[key])
            if x.Index != r.Index:
                raise ValueError("Trade order")
            if x.reason == "unresolved":
                row.append(None)
                continue
            if abs(round(100 * (5 * (x.exit - r.entry) * r.side - fee)) - round(100 * x.net)) > 0:
                raise ValueError("Net mismatch")
            row.append(
                [
                    int(x.exit_s),
                    x.reason,
                    round(100 * x.net),
                    None if pd.isna(x.barrier_s) else int(x.barrier_s),
                ]
            )
        family = v.plan if context == "legacy" else v.family
        rows.append(
            [
                r.date,
                int(r.trigger),
                family,
                v.level,
                v.price,
                r.side,
                int(r.entry_s),
                r.entry,
                v.z_pts,
                abs(r.entry - variants["runner"].at[r.Index, "stop"]),
                row,
            ]
        )
    return dict(accounts=outcomes, entries=rows)


def study():
    check()
    m8 = Path("artifacts/model8")
    prior = bridge.risk.sources(m8, current=True)[0]
    pool = bridge.align(prior, bridge.load_context(Path("artifacts/m8_private")))
    old = bridge.price(pool, Path("data/m2"))
    source = get(OUT / "bridge.json")
    main = get(OUT / "summary.json")
    b = get(OUT / "b-summary.json")
    result = {}
    for stage, years in STAGES.items():
        days = [d for d in CALENDAR if int(d[:4]) in years]
        g = pool[pool.date.isin(days)]
        q = table(years, "pred")
        direct = table(years, "direct")
        result[stage] = {}
        for scenario in PAIR:
            delay, cents = bridge.risk.SCENARIOS[scenario]
            fee = cents / 100
            variants = {
                method: bridge.outcomes(g, old[scenario, method].loc[g.index], cents)
                for method in EXITS
            }
            accounts = {k: bridge.route(v)[0] for k, v in variants.items()}
            pack = result[stage][scenario] = {}
            pack["legacy"] = compare(g, accounts["base"], variants, accounts, days, fee, "legacy")
            for method, row in pack["legacy"]["accounts"].items():
                ref = source["periods"][stage][scenario]["methods"][method]
                if any(row[k] != ref[k] for k in STATS) or row["fixed"] != ref["fixed_net"]:
                    raise ValueError("Legacy mismatch")
            paths = load_paths(years, delay, q)
            # Use constant passing rank only for the first setup benchmark.
            for key in ["first", "joint"]:
                frame = q.assign(joint=5.0, joint_limit=0.0) if key == "first" else q
                orig = route(q, paths, key, scenario)
                accounts = {k: route(frame, paths, "fix_" + k, scenario) for k in EXITS}
                if not orig[["date", "s", "trigger", "side", "net"]].equals(
                    accounts["base"][["date", "s", "trigger", "side", "net"]]
                ):
                    raise ValueError("This comparison requires an observed all-base account")
                variants = {}
                for k in EXITS:
                    v = pd.concat([q[["side"]], paths[k]], axis=1)
                    v["net"] = (v.gross - fee).round(2)
                    variants[k] = v
                pack[key] = compare(q, orig, variants, accounts, days, fee, key)
                if (
                    pack[key]["accounts"]["base"]["net"]
                    != main["periods"][stage][key][scenario]["net"]
                ):
                    raise ValueError("Published results changed")
            first = route(q.assign(rule=5.0, rule_limit=0.0), paths, "rule", scenario)
            full = route(
                q.assign(rule=direct.nonlinear, rule_limit=direct.nonlinear_limit),
                paths,
                "rule",
                scenario,
            )
            if round(float(full.net.sum()), 2) != b["periods"][stage]["nonlinear"][scenario]["net"]:
                raise ValueError("Direct payoff comparison")
            pack["first_mapped"] = dict(
                **risk_stats(first, days, 120), difference=paired(full, first, days)
            )
            print(
                stage,
                scenario,
                "mapped no screen",
                len(first),
                pack["first_mapped"]["net"],
                flush=True,
            )
    return result


if __name__ == "__main__":
    dump(OUT / "lab.json", study())
