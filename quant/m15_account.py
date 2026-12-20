"""One MES at the first visit. Forecast and reserve precede path inspection."""

from collections import Counter

import numpy as np
import pandas as pd

from .m4_account import daily_pnl, stats
from .m13_account import activity, verdict
from .m15_learn import ID, decision, initial_visits

CASES = {"normal": ("n", 372, 6), "stress": ("z", 622, 12)}
POLICIES = ("direct", "hit", "direct_cancel", "hit_cancel")
FIELDS = [
    "policy",
    "scenario",
    "date",
    "s",
    "d",
    "side",
    "forecast",
    "risk",
    "status",
    "reason",
    "entry_s",
    "entry",
    "exit_s",
    "exit",
    "cross_in_transit",
    "gross",
    "cost",
    "net",
    "balance",
]


def inputs(paths, predictions, days):
    if not days or sorted(set(days)) != days:
        raise ValueError("Invalid session grid")
    panel = initial_visits(paths.loc[paths.date.ge(days[0])])
    data = panel.merge(predictions, on=ID, how="outer", validate="one_to_one", indicator=True)
    if not data._merge.eq("both").all() or not set(data.date).issubset(days):
        raise ValueError("Missing or extra visit")
    if not (0.25 * np.ceil(2 * data.excursion) == data.b).all():
        raise ValueError("Unexpected barrier")
    for model in ("direct", "hit"):
        if not np.array_equal(decision(data.d, data[model + "_gross"]), data[model + "_side"]):
            raise ValueError("Invalid gross gate")
    return data


def route(data, policy, scenario, *, extra_reasons=()):
    """Keep the decision log for every approval, including blocked orders."""
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    p, fee, delay = CASES[scenario]
    model = policy.split("_")[0]
    offers = data.assign(side=data[model + "_side"], forecast=data[model + "_gross"])
    offers = offers.loc[offers.side.ne(0)].copy()
    offers["priority"] = -abs(offers.forecast)
    orders = offers.sort_values(["date", "s", "priority", "d"])
    balance = 3_000_000
    day = None
    log = []
    for r in orders.itertuples(index=False):
        if r.date != day:
            day, free, locked, pnl = r.date, 0, False, 0
        risk = round((r.b + r.side * (r.visit - r.level)) * 500) + fee
        if risk <= fee:
            raise ValueError("Nonpositive barrier distance")
        event = dict(
            policy=policy,
            scenario=scenario,
            date=day,
            s=r.s,
            d=r.d,
            side=r.side,
            forecast=r.forecast,
            risk=risk / 100,
        )
        log.append(event)
        if r.s < free:
            event["status"] = "occupied"
        elif locked:
            event["status"] = "halt"
        elif risk > balance - 2_000_000:
            event["status"] = "floor"
        elif risk > min(12_000, 30_000 + pnl):
            event["status"] = "loss_budget"
        else:
            enter = getattr(r, p + "_entry_s")
            start = getattr(r, p + "_entry")
            end = getattr(r, p + "_split")
            free = int(getattr(r, p + "_split_s"))
            reason = getattr(r, p + "_split_reason")
            if free <= r.s or reason not in ("time", "cancel", "gap", "unresolved", *extra_reasons):
                raise ValueError("Invalid release")
            locked = reason in ("gap", "unresolved")
            event.update(status="sent", reason=reason, exit_s=free, balance=balance / 100)
            if reason == "cancel":
                continue
            if not r.s + delay <= enter <= free or not np.isfinite(start):
                raise ValueError("Invalid entry")
            crossed = bool(r.trigger <= enter)
            event["cross_in_transit"] = crossed
            if crossed and policy.endswith("_cancel"):
                free, locked = int(enter), False
                event.update(reason="cancel", exit_s=free)
                continue
            event.update(entry_s=int(enter), entry=start)
            if reason == "unresolved":
                continue
            if not np.isfinite(end) or start % 0.25 or end % 0.25:
                raise ValueError("Bad settlement mark")
            gross = round(500 * r.side * (end - start))
            pnl += gross - fee
            balance += gross - fee
            event.update(
                exit=end,
                gross=gross / 100,
                cost=fee / 100,
                net=(gross - fee) / 100,
                balance=balance / 100,
            )
    out = pd.DataFrame(log, columns=FIELDS)
    for k in ("entry_s", "exit_s", "net", "cost", "gross"):
        out[k] = out[k].astype(float)
    if round(out.net.sum() * 100) != balance - 3_000_000:
        raise ArithmeticError("Settlement mismatch")
    return out


def describe(log, days):
    q = log.loc[log.date.isin(days)]
    sent = q.loc[q.status.eq("sent")]
    return dict(
        **stats(sent, days),
        approval_count=len(q),
        routing=dict(Counter(q.status)),
        activity=activity(sent, days),
        ex_two=round(float(np.sort(daily_pnl(sent, days))[:-2].sum()), 2),
        in_transit=int(sent.cross_in_transit.eq(True).sum()),
        beyond_reserve=int((sent.net < -sent.risk.astype(float)).sum()),
    )


def evaluate(data, days):
    logs, accounts, checks = [], {}, {}
    for policy in POLICIES:
        accounts[policy] = {}
        for scenario in CASES:
            log = route(data, policy, scenario)
            logs.append(log)
            full = describe(log, days)
            for name, block in [("recent", [d for d in days if d >= "2025"])] + [
                (yr, [d for d in days if d.startswith(yr)]) for yr in sorted({d[:4] for d in days})
            ]:
                if block:
                    item = describe(log, block)
                    item.pop("ending")
                    if name == "recent":
                        full[name] = item
                    else:
                        full.setdefault("annual", {})[name] = item
            accounts[policy][scenario] = full
        checks[policy] = verdict(accounts[policy])
    return dict(accounts=accounts, checks=checks), pd.concat(
        [q for q in logs if len(q)] or logs, ignore_index=True
    )
