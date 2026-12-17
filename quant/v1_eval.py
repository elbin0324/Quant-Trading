"""Policy simulation and matched potential-outcome comparisons for frozen SPY forecasts."""

from collections import Counter, defaultdict
from math import fsum

import numpy as np

from .sp_setup import clock
from .sp_study import money, spy_cash
from .v1_exits import REASONS, TARGET
from .v1_panel import HORIZON, POLICIES, SIDES, widths

LABEL = "Integrated"
VARIANTS = [
    (
        LABEL,
        "Calibrated chart and options forecasts. Use the chart estimate alone without a valid options book.",
        {},
    ),
    (
        "Chart only",
        "Same decision clocks and actions with price and volume inputs alone.",
        dict(model=2),
    ),
    ("Quick only", "Choose direction for a three-minute bracket.", dict(policy=0)),
    ("Runner only", "Choose direction for an eight-minute bracket.", dict(policy=1)),
    (
        "Timed only",
        "Choose direction for a five-minute hold, without price barriers.",
        dict(policy=2),
    ),
    (
        "Before calibration",
        "Use the unscaled ensemble forecast with the same cost hurdle.",
        dict(model=1),
    ),
    (
        "Double friction",
        "Two adverse cents on each fill. Signal cost hurdle unchanged.",
        dict(friction=0.02),
    ),
    ("One minute later", "Wait two complete minutes to enter instead of one.", dict(delayed=True)),
    (
        "Target first",
        "Optimistic order for ambiguous bars. Keep original trades fixed.",
        dict(optimistic=True),
    ),
    (
        "30-minute diagnostic",
        "Force the model's best action at half-hour intervals, even below costs. Keep risk limits.",
        dict(forced=True),
    ),
    ("Cash", "No trades, zero return on cash.", dict(flat=True)),
]


def expected(panel, prediction):
    """Estimated net dollars at the decision price. Match spy_cash without reading future fills."""
    sale = panel.spot[:, None] - 0.01
    # A sale at the known spot less one cent is the reference for either side.
    fee = np.floor(np.round(2.0206 + 0.00206 * sale, 8) * 100 + 0.500000001) / 100
    return prediction * (100 * panel.risk[:, None]) - 2.0 - fee


def ticket(p, i, k, forecast, *, delayed=False, friction=0.01, optimistic=False):
    m = p.delayed if delayed else p.marks
    day = str(p.dates[i])
    t = int(p.t[i])
    side = int(SIDES[k])
    stop, target = widths(np.asarray(p.risk[i]))
    sc = int(stop[k]) if np.isfinite(stop[k]) else None
    tc = int(target[k]) if np.isfinite(target[k]) else None
    row = dict(
        date=day,
        time=clock(t),
        minute=t,
        side=side,
        policy=POLICIES[k // 2],
        expected=float(forecast),
        spot=float(p.spot[i]),
        risk=float(p.risk[i]),
        has_book=bool(np.isfinite(p.gamma[i, 0])),
        entry_at=t + (2 if delayed else 1),
        horizon=int(HORIZON[k]),
        stop_cents=sc,
        target_cents=tc,
        signal_row=int(i),
        action=int(k),
    )
    if not m.reason[i, k]:
        return row | dict(reason="missing", missing="entry" if m.entry_at[i, k] < 0 else "exit")
    entry = float(m.entry_px[i, k])
    exit_at = int(m.exit_at[i, k])
    ref = float(m.favorable_px[i, k] if optimistic else m.exit_px[i, k])
    both = bool(m.both[i, k])
    reason = TARGET if optimistic and both else int(m.reason[i, k])
    return row | dict(
        entry_time=clock(row["entry_at"]),
        exit_at=exit_at,
        exit_time=clock(exit_at),
        both=both,
        intrabar=bool(m.intrabar[i, k]),
        reason=REASONS[reason],
        stop=round(entry - side * sc / 100, 6) if sc else None,
        target=round(entry + side * tc / 100, 6) if tc else None,
        **spy_cash(entry, ref, side, friction),
    )


def simulate(panel, net, *, policy=None, forced=False, flat=False, **kwargs):
    """Choose before reading the outcome. Only realized earlier trades affect eligibility."""
    daily = dict.fromkeys(panel.audit, 0.0)
    ledger = []
    missing = []
    if flat:
        return daily, ledger, missing, 0
    start = 0 if policy is None else policy * 2
    end = 6 if policy is None else start + 2
    actions = net[:, start:end].argmax(axis=1) + start
    edge = net[np.arange(len(net)), actions]
    eligible = panel.dates >= "2020"
    if not np.isfinite(edge[eligible]).all():
        raise ValueError("Missing test prediction")
    eligible &= ((panel.t - 35) % 30 == 0) if forced else (edge >= 1.0)
    rows = np.flatnonzero(eligible)
    last = None
    for i in rows:
        day = str(panel.dates[i])
        if last != day:
            last = day
            attempts = 0
            free = 0
        if panel.t[i] < free or attempts >= 8 or daily[day] <= -150:
            continue
        trade = ticket(panel, i, int(actions[i]), edge[i], **kwargs)
        attempts += 1
        if trade["reason"] == "missing":
            missing.append(trade)
            free = 390
            continue
        ledger.append(trade)
        daily[day] = money(daily[day] + trade["net"])
        free = trade["exit_at"] + 2
    return daily, ledger, missing, len(rows)


def paired_interval(daily):
    """Monthly circular block bootstrap for the calendar daily mean including zeros."""
    months, idx = np.unique([k[:7] for k in daily], return_inverse=True)
    n = len(months)
    totals = np.bincount(idx, weights=list(daily.values()))
    days = np.bincount(idx)
    rng = np.random.default_rng(20417)
    starts = rng.integers(n, size=(5000, (n + 2) // 3, 1))
    sample = ((starts + np.arange(3)) % n).reshape(5000, -1)[:, :n]
    draws = totals[sample].sum(axis=1) / days[sample].sum(axis=1)
    return np.quantile(draws, [0.025, 0.975]).tolist()


def summary(daily, trades, missing):
    gains = fsum(r["net"] for r in trades if r["net"] > 0)
    losses = -fsum(r["net"] for r in trades if r["net"] < 0)
    net = money(gains - losses)
    if net != money(fsum(daily.values())):
        raise ValueError("Ledger and daily cash differ")
    path = np.cumsum([0.0] + list(daily.values()))
    profit = defaultdict(float)
    for d, v in daily.items():
        profit[d[:7]] += v
    observed = {t["date"] for t in trades}
    return dict(
        net=net,
        gross=money(fsum(r["gross"] for r in trades)),
        trades=len(trades),
        active_days=len(observed),
        active_months=len({d[:7] for d in observed}),
        days=len(daily),
        win_rate=sum(r["net"] > 0 for r in trades) / len(trades) if trades else None,
        profit_factor=gains / losses if losses else None,
        drawdown=money(np.max(np.maximum.accumulate(path) - path)),
        worst_day=min(daily.values()),
        without_best=money(net - max(daily.values())),
        without_month=money(net - max(profit.values())),
        interval=paired_interval(daily),
        unresolved=len(missing),
        worst_trade=min((r["net"] for r in trades), default=None),
        with_options=sum(r["has_book"] for r in trades),
        ambiguous=sum(r["both"] for r in trades),
    )


def counts(name, trades):
    exits = Counter(r["reason"] for r in trades)
    complete = [r for r in trades if r["reason"] != "missing"]
    return dict(
        name=name,
        trades=len(complete),
        net=money(fsum(r["net"] for r in complete)),
        gross=money(fsum(r["gross"] for r in complete)),
        stops=exits["stop"],
        targets=exits["target"],
        timed=exits["time"],
        both=sum(r["both"] for r in complete),
        unresolved=exits["missing"],
    )


def matched(panel, net, trades):
    rows = []
    for j, name in enumerate(POLICIES):
        alternatives = []
        for r in trades:
            i = r["signal_row"]
            k = 2 * j + r["action"] % 2
            alternatives.append(ticket(panel, i, k, net[i, k]))
        rows.append(counts(name, alternatives))
    return rows


def evaluate(panel, scores):
    if list(panel.audit) != sorted(panel.audit):
        raise ValueError("Expected chronological sessions")
    results = {}
    variants = []
    estimates = {i: expected(panel, scores[:, i]) for i in (1, 2, 3)}
    for name, description, options in VARIANTS:
        kw = options.copy()
        net = estimates[kw.pop("model", 3)]
        if kw.get("optimistic"):
            base_daily, base, gaps, n = results[LABEL]
            daily = dict.fromkeys(base_daily, 0.0)
            trades = []
            for t in base:
                r = ticket(panel, t["signal_row"], t["action"], t["expected"], optimistic=True)
                trades.append(r)
                daily[r["date"]] = money(daily[r["date"]] + r["net"])
        else:
            daily, trades, gaps, n = simulate(panel, net, **kw)
        results[name] = daily, trades, gaps, n
        variants.append(
            dict(
                name=name, description=description, opportunities=n, **summary(daily, trades, gaps)
            )
        )
    daily, trades, gaps, n = results[LABEL]
    stats = summary(daily, trades, gaps)
    calendar = panel.audit
    years = []
    for year in sorted({day[:4] for day in calendar}):
        by_day = {d: v for d, v in daily.items() if d.startswith(year)}
        subset = [r for r in trades if r["date"].startswith(year)]
        unresolved = [r for r in gaps if r["date"].startswith(year)]
        years.append(
            dict(
                year=year,
                observed_days=sum(calendar[d]["decisions"] > 0 for d in by_day),
                gamma_days=sum(bool(calendar[d]["chain"]) for d in by_day),
                decisions=sum(calendar[d]["decisions"] for d in by_day),
                **summary(by_day, subset, unresolved),
            )
        )
    diff = {d: money(v - results["Chart only"][0][d]) for d, v in daily.items()}
    stats["paired_interval"] = paired_interval(diff)
    stats["coverage"] = sum(a["decisions"] for a in calendar.values()) / (171 * len(daily))
    stats["decisions"] = sum(a["decisions"] for a in calendar.values())
    stats["opportunities"] = n
    stats["net_with_book"] = money(fsum(r["net"] for r in trades if r["has_book"]))
    stats["net_without_book"] = money(fsum(r["net"] for r in trades if not r["has_book"]))
    checks = {
        "At least 100 trades": stats["trades"] >= 100,
        "At least 24 active months": stats["active_months"] >= 24,
        "At least 90% of clocks observed": stats["coverage"] >= 0.9,
        "All selected trades resolved": not gaps,
        "Profitable every full year": all(y["net"] > 0 for y in years if y["year"] != "2026"),
        "Positive lower bound vs cash": stats["interval"][0] > 0,
        "Positive lower bound vs chart": stats["paired_interval"][0] > 0,
        "Positive with double friction": variants[6]["net"] > 0 and not variants[6]["unresolved"],
        "Positive with extra delay": variants[7]["net"] > 0 and not variants[7]["unresolved"],
        "Positive excluding best month": stats["without_month"] > 0,
    }
    info = dict(
        title="SPY · Model 1",
        status="Forward review" if all(checks.values()) else "Research only",
        start=min(daily),
        end=max(daily),
        stats=stats,
        years=years,
        daily=daily,
        variants=variants,
        exits=[
            counts(name, [r for r in trades + gaps if r["policy"] == name]) for name in POLICIES
        ],
        matched_exits=matched(
            panel, estimates[3], trades + [g for g in gaps if g["missing"] == "exit"]
        ),
        checks=checks,
    )
    return info, results, estimates
