"""Price the Model 9 exit menu on the original Model 8 forecasts, directions and orders."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_exit
from quant.m7_account import STATE
from tools import m8_risk as risk
from tools.m8_targets import POLICY, PROFILE, target_changes

CAP = PROFILE["position_cap"]
KEY = risk.IDENTITY
CONTROLS = ("base", "uncap")
CONTRASTS = (
    ("stop", "base"),
    ("runner", "uncap"),
    ("uncap", "base"),
    ("runner", "stop"),
    ("scalp", "stop"),
    ("trail", "runner"),
    ("stall", "runner"),
    ("quick", "scalp"),
)
PROTOCOL = Path(__file__).resolve().parents[1] / "docs/m9-bridge.md"


def digest():
    protocol = PROTOCOL.read_text().partition("\n## Replay results")[0].rstrip()
    return hashlib.sha256(protocol.encode()).hexdigest()


def load_context(folder):
    """Project just the decision-time columns from the old private panels."""
    import duckdb

    paths = [str(folder / f"{y}.parquet") for years in risk.STAGES.values() for y in years]
    with duckdb.connect(config={"threads": 1}) as db:
        return db.read_parquet(paths).project(", ".join(KEY + STATE + ["z_pts"])).df()


def align(offers, context):
    """Keep the signed forecast, even on an order against the conventional direction."""
    ctx = offers[KEY + ["reaction", "cue", "pts"]].merge(
        context, on=KEY, how="outer", validate="one_to_one"
    )
    if (
        len(ctx) != len(offers)
        or ctx.isna().any().any()
        or not ctx.d.isin([-1, 1]).all()
        or not np.array_equal(ctx.cue, np.where(ctx.plan.isin(["break", "retest"]), ctx.d, -ctx.d))
        or not np.array_equal(ctx.z_pts, ctx.pts)
    ):
        raise ValueError("Mismatched Model 8 signal context, width or setup")
    pool = risk.signals(offers, POLICY)
    a = pool.merge(ctx.drop(columns="pts"), on=KEY, how="left", validate="one_to_one")
    if not a[KEY].equals(pool[KEY]) or not np.array_equal(a.side, np.sign(a.reaction)):
        raise ValueError("Changed Model 8 order priority or side")
    a["agreement"] = np.where(a.cue.eq(a.side), "agreed", "opposed")
    return a


def price(pool, tape):
    """Check the full replay against prefix-only instructions and both old path controls."""
    if not pool.date.is_monotonic_increasing:
        raise ValueError("Unordered signals")
    extras = ["stop_pts", "max_minutes", "clipped"]
    values = {(scenario, name): [] for scenario in risk.SCENARIOS for name in m9_exit.EXITS}
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples(index=False):
            i = t.searchsorted(row.s)
            if i >= len(t) or t[i] != row.s or p[i] != row.mark:
                raise ValueError("Contact does not match the tape")
            k = t.searchsorted(row.trigger, side="right")
            plans = m9_exit.plans(t[:k], p[:k], row)
            for scenario, (delay, _) in risk.SCENARIOS.items():
                replay = m9_exit.replay(t, p, row, delay)
                for name in m9_exit.EXITS:
                    plan, path = plans[name], replay[name]
                    if any(path[key] != v for key, v in plan.items()):
                        raise ValueError("Exit terms differ from the trigger-only plan")
                    if name in CONTROLS:
                        old = row if name == "base" else row._replace(target_pts=np.inf)
                        expected = risk.paths(t, p, old, delay)[0]
                        if any(path.get(f) != expected.get(f) for f in risk.PATH_FIELDS):
                            raise ValueError(f"{name} path differs from the Model 8 replay")
                    values[scenario, name].append(
                        [path.get(f) for f in risk.PATH_FIELDS] + [plan[f] for f in extras]
                    )
    return {
        k: pd.DataFrame(rows, columns=risk.PATH_FIELDS + extras, index=pool.index)
        for k, rows in values.items()
    }


def outcomes(pool, priced, fee):
    """Reserve the initial width from the prefix, even for an early or trailing exit."""
    a = pool.drop(columns=["max_minutes", "target_pts"]).assign(pts=priced.stop_pts)
    if not a.pts.between(4, 20).all() or (a.pts % risk.TICK).any():
        raise ValueError("Invalid initial risk")
    return risk.outcomes(a, priced, PROFILE, fee)


def route(a):
    # The old router releases ordinary fills after exit + 300s. Treat the two new
    # ordinary fill types the same way, preserving their actual reasons for analysis.
    reason = a.reason.replace({"stall": "time", "trail": "stop"})
    rows, blocks = risk.account(a.assign(reason=reason), CAP)
    rows["reason"] = a.loc[rows.index, "reason"]
    return rows, blocks


def usd(value):
    return round(float(value), 2)


def breakdown(before, after):
    """Crossings use net of costs. Contributions include partial savings and partial givebacks."""
    if not before.index.equals(after.index) or before.isna().any() or after.isna().any():
        raise ValueError("Expected paired resolved outcomes")
    delta = after - before
    winners, losers = delta[before > 0], delta[before < 0]
    return dict(
        n=len(delta),
        prior_net=usd(before.sum()),
        net=usd(after.sum()),
        change=usd(delta.sum()),
        improved=int((delta > 0).sum()),
        worse=int((delta < 0).sum()),
        prior_wins=len(winners),
        prior_losses=len(losers),
        win_to_loss=int(((before > 0) & (after < 0)).sum()),
        loss_to_win=int(((before < 0) & (after > 0)).sum()),
        winners_gained=usd(winners.clip(lower=0).sum()),
        winners_gave_back=usd(winners.clip(upper=0).sum()),
        losses_saved=usd(losers.clip(lower=0).sum()),
        losses_deepened=usd(losers.clip(upper=0).sum()),
    )


def paired_daily(a, b, dates):
    delta = risk.daily_pnl(a, dates) - risk.daily_pnl(b, dates)
    return dict(change=usd(delta.sum()), paired_ci=risk.interval(delta, dates))


def fixed_details(before, after, dates):
    """Non-routable diagnostic applied to all original completed entries."""
    if after.reason.isin(["unresolved", "cancel"]).any():
        return None
    out = breakdown(before.net, after.net)
    out.update(
        paired_ci=paired_daily(after, before, dates)["paired_ci"],
        exits=after.reason.value_counts().to_dict(),
        narrower=int((after.pts < before.pts).sum()),
        wider=int((after.pts > before.pts).sum()),
        clipped=int(after.clipped.sum()),
        risk_overruns=int((after.net < -after.risk).sum()),
    )
    for field in ("plan", "reason", "agreement"):
        out["by_" + field] = {
            name: breakdown(group.net, after.loc[group.index, "net"])
            for name, group in before.groupby(field)
        }
    return out


def compare(base, rows, a, dates, blocks):
    """Separate unchanged-entry economics from timing, budget and replacement effects."""
    stats = risk.risk_stats(rows, dates, CAP)
    ref, done = risk.fills(base), risk.fills(rows)
    fixed = a.loc[ref.index]
    delta = risk.paired(rows, base, a, dates)
    if stats["unresolved"]:
        delta.update(change=None, paired_ci=None)
    stats.update(blocks, **delta)
    stats.update(
        exits=rows.reason.value_counts().to_dict(),
        lost_active_days=len(set(ref.date) - set(done.date)),
        clipped=int(done.clipped.sum()),
        overrun_usd=usd((-done.net - done.risk).clip(lower=0).sum()),
        by_plan={
            name: dict(n=len(group), net=usd(group.net.sum()), losses=int((group.net < 0).sum()))
            for name, group in done.groupby("plan")
        },
        fixed=fixed_details(ref, fixed, dates),
    )
    return stats


def check_control(name, stats, rows, base, a, ledger, expected, archived):
    if name == "base":
        risk.verify_control(rows, stats, ledger, expected)
        pd.testing.assert_frame_equal(
            rows[STATE].reset_index(drop=True),
            ledger[STATE].reset_index(drop=True),
            check_dtype=False,
            check_exact=True,
        )
    old = {**stats, **target_changes(base, a)}
    for field, value in archived.items():
        if old[field] != value:
            raise ValueError(f"{name} differs from Model 8 targets on {field}")


def contrasts(fixed, accounts, dates):
    """Use original Model 8 entries for both fixed legs, even when neither leg is base."""
    result = {}
    for new, old in CONTRASTS:
        a, b = fixed[new], fixed[old]
        direct = total = None
        if not a.net.isna().any() and not b.net.isna().any():
            direct = breakdown(b.net, a.net)
            direct["paired_ci"] = paired_daily(a, b, dates)["paired_ci"]
        if not any(accounts[k].reason.eq("unresolved").any() for k in (new, old)):
            total = paired_daily(accounts[new], accounts[old], dates)
        result[f"{new}-{old}"] = dict(fixed=direct, routed=total)
    return result


def study(folder, private, tape):
    protocol = digest()
    offers, ledger, expected, sources = risk.sources(folder, current=True)
    data = (folder / "targets.json").read_bytes()
    targets = json.loads(data)
    sha = hashlib.sha256(data).hexdigest()
    manifest = json.loads((folder / "sha256.json").read_bytes())
    if sha != manifest["targets.json"] or sources != targets["sources"]:
        raise ValueError("The published controls must share the original Model 8 sources")
    pool = align(offers, load_context(private))
    if len(offers) != targets["offers"] or len(pool) != targets["scored_in"][POLICY]:
        raise ValueError("Changed opportunity set")
    priced = price(pool, tape)
    report = dict(
        protocol_sha256=protocol,
        sources={**sources, "targets.json": sha},
        policy=POLICY,
        offers=len(offers),
        passing=len(pool),
        opposed=int(pool.side.ne(pool.cue).sum()),
        start=risk.START / 100,
        floor=risk.FLOOR / 100,
        session_limit=risk.SESSION / 100,
        position_cap=CAP,
        periods={},
    )
    for stage, years in risk.STAGES.items():
        dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
        candidates = pool[pool.date.isin(dates)]
        table = report["periods"][stage] = {}
        for scenario, (_, fee) in risk.SCENARIOS.items():
            fixed, accounts = {}, {}
            prior = ledger[
                ledger.policy.eq(POLICY) & ledger.date.isin(dates) & ledger.scenario.eq(scenario)
            ]
            methods = {}
            for name in m9_exit.EXITS:
                paths = priced[scenario, name].loc[candidates.index]
                a = outcomes(candidates, paths, fee)
                rows, blocks = route(a)
                accounts[name] = rows
                base = accounts["base"]
                fixed[name] = a.loc[risk.fills(base).index]
                stats = compare(base, rows, a, dates, blocks)
                if name in CONTROLS:
                    check_control(
                        name,
                        stats,
                        rows,
                        base,
                        a,
                        prior,
                        expected[stage][POLICY][scenario],
                        targets["periods"][stage][POLICY]["uncapped" if name == "uncap" else name][
                            scenario
                        ],
                    )
                methods[name] = stats
            table[scenario] = dict(methods=methods, contrasts=contrasts(fixed, accounts, dates))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model8", type=Path, default=Path("artifacts/model8"))
    parser.add_argument("--private", type=Path, default=Path("artifacts/m8_private"))
    parser.add_argument("--tape", type=Path, default=Path("data/m2"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/model9/bridge.json"))
    args = parser.parse_args()
    result = study(args.model8, args.private, args.tape)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
