"""Post-study capacity check. Same fitted forecasts, only the permitted contact clock differs."""

import json

from quant.m4_account import daily_pnl, interval
from quant.m6_account import POLICIES, STAGES, account, choose, frames, summary
from quant.m6_panel import BOOKS, OUT
from quant.m6_study import check, get
from quant.m6_train import NONFILLS, outcomes


def compare(a, key, days, ordinary):
    full_choice = choose(a, key)
    full = account(a, key, "normal", full_choice)
    rows = full[~full.reason.isin(NONFILLS)]
    if len(rows) != ordinary["n"] or round(rows.net.sum(), 2) != ordinary["net"]:
        raise ValueError("Could not reproduce frozen account")
    counts = {}
    counts["before"] = int((rows.s < 55800).sum())
    counts["cash"] = int(rows.s.between(55800, 79200, inclusive="left").sum())
    counts["after"] = int((rows.s >= 79200).sum())
    cash = a[a.s.between(55800, 79200, inclusive="left")].reset_index(drop=True)
    value = choose(cash, key)
    stats = {}
    for scenario in ("normal", "both"):
        ledger = account(cash, key, scenario, value)
        stats[scenario] = summary(ledger, days)
        if scenario == "normal":
            diff = daily_pnl(ledger, days) - daily_pnl(full, days)
            delta = dict(
                net=round(float(diff.sum()), 2), per_day=float(diff.mean()), ci=interval(diff, days)
            )
    return dict(original_fills_by_contact=counts, cash_only=stats, delta=delta)


def run(stage):
    a, _ = frames(STAGES[stage])
    report = get(OUT / (stage + ".json"))
    days = report["days"]
    results = {
        k: compare(a, k, days, report["table"][k]["normal"]) for k in POLICIES if k not in BOOKS
    }
    cash = a[a.s.between(55800, 79200, inclusive="left")]
    labels = outcomes(cash)
    return dict(
        policies=results,
        cash_contacts=len(cash),
        net_per_cash_contact=labels.mean().to_dict(),
        unresolved=labels.isna().sum().to_dict(),
    )


if __name__ == "__main__":
    check()
    print(json.dumps({s: run(s) for s in STAGES}, indent=2, allow_nan=False))
