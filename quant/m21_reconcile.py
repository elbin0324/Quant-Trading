"""Reconstruct V21 cash and funding solely from published tables. No simulator imports."""

from collections import Counter, defaultdict
from math import ceil, isfinite

import pandas as pd

SCENARIOS = {6: ("n", 372), 12: ("z", 622)}
BOOKS = (
    "base_static",
    "base_dynamic",
    "full_static",
    "full_dynamic",
    "full_trail",
    "full_fixed120",
    "full_runner120",
    "full_split120",
    "full_fixed240",
    "full_runner240",
    "full_split240",
)
PAIRS = {
    "base_static": "base_dynamic",
    "full_static": "full_dynamic",
    "full_fixed120": "full_split120",
    "full_fixed240": "full_split240",
    "full_runner120": "full_split120",
    "full_runner240": "full_split240",
}


def _require(ok, why):
    if not ok:
        raise ValueError("V21 settlement mismatch: " + why)


def _check(row, **values):
    if not isinstance(row, dict):
        row = row._asdict()
    for k, v in values.items():
        x = row[k]
        _require(
            (pd.isna(x) and pd.isna(v)) or (pd.notna(x) and pd.notna(v) and x == v),
            f"{k}: expected {v}, got {x}",
        )


def _integer(x):
    _require(pd.notna(x) and int(x) == x, "expected a whole tick, clock, count or cent")
    return int(x)


def _action(name, scored, p, deterministic):
    if name.endswith("_static") or "_fixed" in name:
        return "static"
    if name == "full_trail" or deterministic:
        return "trail"
    lag = SCENARIOS[p.delay][0]
    sign = "long" if p.side > 0 else "short"
    use = getattr(scored, f"{lag}_{sign}_trail")
    _require(use in (0, 1) and (not use or pd.notna(p.touch_s)), "illegal learned switch")
    return "trail" if use else "static"


def _sale(p, name, horizon):
    """Each unit takes its own level and pays one round trip."""

    def leg(k):
        return getattr(p, name + "_" + k)

    if leg("reason") == "unresolved":
        _require(
            all(pd.isna(leg(k)) for k in ("exit", "exit_s", "net", "gross")), "unresolved cash"
        )
        return None
    _require(
        leg("reason") in {"target", "trail", "stop", "time", "review", "gap"}, "unknown reason"
    )
    trigger, due, when = leg("trigger_s"), _integer(leg("due_s")), _integer(leg("exit_s"))
    _require(p.s + p.delay <= p.entry_s <= when and due <= when, "invalid clock")
    if not leg("gap"):
        _require(leg("reason") != "gap", "inconsistent gap")
        deadline = p.s + horizon
        if pd.notna(trigger):
            _require(p.entry_s < trigger < deadline, "trigger outside exposure")
            deadline = min(deadline, _integer(trigger) + p.delay)
        _require(
            due == deadline and (leg("reason") == "time") == (deadline == p.s + horizon),
            "leg deadline",
        )
    gross = 125 * int(p.side) * (_integer(leg("exit")) - _integer(p.entry))
    net = gross - SCENARIOS[p.delay][1]
    _require(leg("gross") == gross and leg("net") == net, "leg dollars")
    return net


def _position(name, q, score, p, row, horizon, deterministic):
    """Reconstruct sales as one observation per lot. Aggregate tied credits together."""
    managed = _action(name, score, p, deterministic)
    split = "_split" in name and q >= 2
    arms = [managed] * q
    if split:
        arms[0] = "early"
    _check(
        row,
        entry_s=p.entry_s,
        entry=p.entry,
        entry_gap=p.entry_gap,
        touch_s=p.touch_s,
        runner=managed,
        early_qty=int(split),
    )
    for dest, source in (("", managed), ("early_", "early" if split else None)):
        for field in ("exit", "exit_s", "trigger_s", "reason", "due_s"):
            x = None if source is None else getattr(p, source + "_" + field)
            _check(row, **{dest + field: x})
    gap = bool(p.entry_gap) or any(getattr(p, arm + "_gap") for arm in arms)
    sales = Counter()
    missing = False
    seconds = 0
    for arm in arms:
        amount = _sale(p, arm, horizon)
        if amount is None:
            missing = True
        else:
            when = int(getattr(p, arm + "_exit_s"))
            seconds += when - int(p.entry_s)
            sales[when] += amount
    value = sum(sales.values())
    _check(row, gap=int(gap), known_net_cents=value)
    if missing:
        _check(
            row,
            net_cents=None,
            gross_cents=None,
            cost_cents=None,
            balance_cents=None,
            release_s=None,
            matched_dynamic_cents=None,
        )
        return None
    release = max(sales)
    fees = SCENARIOS[p.delay][1] * q
    _check(
        row,
        release_s=release,
        open_seconds=release - p.entry_s,
        contract_seconds=seconds,
        net_cents=value,
        cost_cents=fees,
        gross_cents=value + fees,
    )
    # Independent of how the raw marks are reconstructed, they must include
    # the opening friction, the final net and the drawdown to that final mark.
    loss, peak, dd = map(_integer, (row.mae_cents, row.mfe_cents, row.drawdown_cents))
    _require(
        loss >= max(fees, -value)
        and peak >= max(0, value)
        and max(loss, peak - value) <= dd <= loss + peak,
        "impossible joint excursion",
    )
    matched = None
    if name in PAIRS:
        other = PAIRS[name]
        prices = [_sale(p, _action(other, score, p, deterministic), horizon)] * q
        if "_split" in other and q >= 2:
            prices[0] = _sale(p, "early", horizon)
        if None not in prices:
            matched = sum(prices)
    _check(row, matched_dynamic_cents=matched)
    return sales


def _fund(
    days, name, delay, signals, observed, potentials, posted, summary, horizon, deterministic
):
    lots = [1] if name[-3:] not in ("120", "240") else [3, 2, 1]
    limit = 24000 if name.endswith("240") else 12000
    field = name.split("_")[0] + "_side"
    cash = high = mark_high = 3000000
    dd = mark_dd = 0
    lock = False
    statuses = Counter()
    cohort = {}
    _require(len(posted) == len(days) and set(posted) == set(days), "daily grid")
    _require(sum(map(len, signals.values())) == len(observed), "approval coverage")
    for day in days:
        opened = cash
        close_min = low = cash
        halt = False
        flat = 0
        disabled = lock
        count = sent = units = fees = known = 0
        fixed = 0 if name in PAIRS else None
        for signal in signals.get(day, ()):
            s = _integer(signal.s)
            side = _integer(getattr(signal, field))
            row = observed.get((day, s))
            _require(row is not None, "missing approval")
            _check(row, side=side, r=signal.r)
            reserve = 125 * _integer(signal.r) + SCENARIOS[delay][1]
            quantity = 0
            if disabled:
                status = "locked"
            elif s < flat:
                status = "occupied"
            elif halt:
                status = "halt"
            elif cash - reserve < 2000000:
                status = "floor"
            else:
                status = "loss_budget"
                for amount in lots:
                    after = cash - amount * reserve
                    if amount * reserve <= limit and after >= 2000000 and after >= opened - 30000:
                        quantity = amount
                        status = "sent"
                        break
            _check(
                row,
                status=status,
                qty=quantity,
                risk_cents=quantity * reserve if quantity else None,
            )
            statuses[status] += 1
            if not quantity:
                _check(
                    row,
                    entry=None,
                    exit=None,
                    runner=None,
                    release_s=None,
                    balance_cents=None,
                    net_cents=None,
                    matched_dynamic_cents=None,
                )
                continue
            sent += 1
            p = potentials[day, s, side, delay]
            sales = _position(name, quantity, signal, p, row, horizon, deterministic)
            known += _integer(row.known_net_cents)
            if sales is None:
                lock = True
                flat = float("inf")
                continue
            cohort[day, s, side] = row
            count += 1
            units += quantity
            fees += quantity * SCENARIOS[delay][1]
            halt = bool(row.gap)
            flat = max(sales)
            if fixed is not None:
                fixed = (
                    None
                    if pd.isna(row.matched_dynamic_cents)
                    else fixed + int(row.matched_dynamic_cents)
                )
            bottom = cash - int(row.mae_cents)
            mark_dd = max(mark_dd, mark_high - bottom, int(row.drawdown_cents))
            mark_high = max(mark_high, cash + int(row.mfe_cents))
            low = min(low, bottom)
            for stamp in sorted(sales):
                cash += sales[stamp]
                high = max(high, cash)
                close_min = min(close_min, cash)
                dd = max(dd, high - cash)
            _check(row, balance_cents=cash)
        derived = dict(
            n=count,
            contracts=units,
            net_cents=cash - opened,
            gross_cents=cash - opened + fees,
            cost_cents=fees,
            matched_dynamic_cents=fixed,
            balance_cents=cash,
            peak_deficit_cents=opened - low,
            settled_deficit_cents=opened - close_min,
            below_floor=int(low < 2000000),
            marked_drawdown_cents=mark_dd,
            settled_drawdown_cents=dd,
        )
        _check(
            posted[day],
            sent=sent,
            known_n=count,
            known_net_cents=known,
            **(dict.fromkeys(derived) if lock else derived),
        )
    _require(summary["routing"] == dict(statuses), "status totals")
    _check(
        summary,
        complete=not lock,
        approvals=len(observed),
        sent=statuses["sent"],
        known_n=len(cohort),
        unknown=int(lock),
        known_net_cents=sum(int(x.known_net_cents) for x in posted.values()),
    )
    if lock:
        _check(summary, n=None, net_cents=None, ending_cents=None, matched_dynamic_cents=None)
        return None
    rows = list(cohort.values())
    costs = sum(int(r.qty) * SCENARIOS[delay][1] for r in rows)
    ds = list(posted.values())
    fixed = [x.matched_dynamic_cents for x in ds]
    _check(
        summary,
        n=len(rows),
        contracts=sum(r.qty for r in rows),
        net_cents=cash - 3000000,
        gross_cents=cash - 3000000 + costs,
        cost_cents=costs,
        ending_cents=cash,
        marked_drawdown_cents=mark_dd,
        settled_drawdown_cents=dd,
        active=sum(x.n > 0 for x in ds),
        one_to_three=sum(x.n in (1, 2, 3) for x in ds),
        days_over_budget=sum(x.settled_deficit_cents > 30000 for x in ds),
        marked_days_over_budget=sum(x.peak_deficit_cents > 30000 for x in ds),
        marked_days_below_floor=sum(x.below_floor for x in ds),
        over_reserve=sum(-r.net_cents > r.risk_cents for r in rows),
        interim_over_reserve=sum(r.mae_cents > r.risk_cents for r in rows),
        worst_day_cents=min(x.net_cents for x in ds),
        worst_marked_day_cents=-max(x.peak_deficit_cents for x in ds),
        worst_trade_cents=min((x.net_cents for x in rows), default=None),
        worst_mae_cents=max((x.mae_cents for x in rows), default=None),
        open_seconds=sum(r.open_seconds for r in rows),
        contract_seconds=sum(r.contract_seconds for r in rows),
        gaps=sum(r.gap for r in rows),
        early_targets=sum(r.early_reason == "target" for r in rows if pd.notna(r.early_reason)),
        learned_trails=sum(r.runner == "trail" and pd.notna(r.touch_s) for r in rows)
        if name != "full_trail" and not deterministic
        else 0,
        matched_dynamic_cents=None if any(pd.isna(v) for v in fixed) else sum(fixed),
    )
    _require(
        summary["qty"] == {str(q): sum(x.qty == q for x in rows) for q in (1, 2, 3)}, "lot count"
    )
    return cohort


def _differences(record, a, b):
    if a is None or b is None:
        _check(record, complete=False, delta_cents=None)
        return
    shared = a.keys() & b.keys()
    extras = b.keys() - a.keys()
    other = a.keys() - b.keys()

    def change(keys, basis):
        vals = [a[k].matched_dynamic_cents for k in keys]
        if any(pd.isna(v) for v in vals):
            return None
        if basis:
            return sum(vals) - sum(a[k].net_cents for k in keys)
        return sum(b[k].net_cents for k in keys) - sum(vals)

    _check(
        record,
        complete=True,
        common=len(shared),
        added=len(extras),
        displaced=len(other),
        changed_qty=sum(a[k].qty != b[k].qty for k in shared),
        delta_cents=sum(x.net_cents for x in b.values()) - sum(x.net_cents for x in a.values()),
        added_cents=sum(b[k].net_cents for k in extras),
        displaced_cents=sum(a[k].net_cents for k in other),
        matched_delta_cents=change(a.keys(), True),
        management_cents=change(shared, True),
        size_cents=change(shared, False),
    )


def verify(
    days, events, paths, scores, ledger, daily, accounts, *, horizon=600, deterministic=False
):
    """Reject disagreement between the released account, forecasts and delayed legs."""
    _require(horizon in (600, 1800, 7200) and type(deterministic) is bool, "scenario")
    if horizon == 7200:
        _require(events.s.between(27000, 27009).all(), "overnight decision clock")
    if deterministic:
        flags = ["n_long_trail", "n_short_trail", "z_long_trail", "z_short_trail"]
        _require(scores[flags].isin([1]).all().all(), "expected unconditional ratchet")
    days = list(days)
    ids = ["date", "s"]
    _require(days and days == sorted(set(days)) and events.date.isin(days).all(), "calendar")
    _require(len(events) == len(scores) and len(paths) == 4 * len(events), "population")
    _require(not paths.duplicated([*ids, "side", "delay"]).any(), "duplicate path")
    sig = events[ids + ["r"]].merge(scores, on=ids, validate="one_to_one")
    _require(len(sig) == len(scores), "score keys")
    accepted = {}
    for level in ("base", "full"):
        side = level + "_side"
        _require(sig[side].isin((1, -1, 0)).all(), "market direction")
        accepted[level] = defaultdict(list)
        for r in sig.loc[sig[side] != 0].sort_values(ids).itertuples(index=False):
            accepted[level][r.date].append(r)
    selected = ledger.loc[ledger.status == "sent", [*ids, "side"]].drop_duplicates()
    p = paths.merge(selected, on=[*ids, "side"], validate="many_to_one")
    potentials = {(x.date, x.s, x.side, x.delay): x for x in p.itertuples(index=False)}
    _require(not ledger.duplicated([*ids, "policy", "scenario"]).any(), "duplicate ledger")
    _require(not daily.duplicated(["date", "policy", "scenario"]).any(), "duplicate summary")
    _require(len(daily) == len(BOOKS) * 2 * len(days), "daily coverage")
    _require(set(accounts["policies"]) == set(BOOKS), "policy set")
    _require(
        ledger.policy.isin(BOOKS).all() and ledger.scenario.isin(SCENARIOS).all(), "unknown ledger"
    )
    for delay in SCENARIOS:
        cohorts = {}
        for name in BOOKS:

            def table(frame):
                return frame.loc[(frame.policy == name) & (frame.scenario == delay)].itertuples(
                    index=False
                )

            totals = accounts["policies"][name][str(delay)]
            cohorts[name] = _fund(
                days,
                name,
                delay,
                accepted[name.split("_")[0]],
                {(x.date, x.s): x for x in table(ledger)},
                potentials,
                {x.date: x for x in table(daily)},
                totals,
                horizon,
                deterministic,
            )
        for original, challenger in PAIRS.items():
            record = accounts["comparisons"][challenger + "_vs_" + original][str(delay)]
            _check(record, control=original, alternative=challenger)
            _differences(record, cohorts[original], cohorts[challenger])


def verify_rule(days, events, paths, scores, ledger, daily, accounts, *, mirror=False):
    """Check V23's released response, veto and account mapping using original scores."""
    ids = ["date", "s"]
    _require(type(mirror) is bool, "reverse selector")
    _require(not events.duplicated(["date", "kind", "d"]).any(), "rearmed range side")
    fields = ids + [
        "d",
        "rule",
        "mark",
        "band",
        "level_tick",
        "sweep_s",
        "sweep_mark",
        "kind",
        "r",
        "atr_ticks",
        "high_tick",
        "low_tick",
        "freeze_s",
    ]
    joined = events[fields].merge(
        scores[ids + ["full_side", "base_side", "predicted_gross"]], on=ids, validate="one_to_one"
    )
    _require(len(joined) == len(events) == len(scores), "response keys")
    for row in joined.itertuples(index=False):
        d, b = _integer(row.d), _integer(row.band)
        mark, level = _integer(row.mark), _integer(row.level_tick)
        sweep, decision = _integer(row.sweep_s), _integer(row.s)
        opening = {"pre": 55800, "open": 57600}.get(row.kind)
        _require(
            opening is not None
            and opening <= _integer(row.freeze_s) <= min(opening + 9, sweep)
            and 60 <= decision - sweep <= 69
            and decision <= 77355,
            "invalid range response clock",
        )
        _require(
            b >= 2 and abs(d) == 1 and d * (_integer(row.sweep_mark) - level) >= b,
            "invalid outward penetration",
        )
        _require(
            isfinite(row.atr_ticks)
            and row.atr_ticks > 0
            and _integer(row.r) == max(12, ceil(2 * row.atr_ticks))
            and b == max(2, ceil(row.atr_ticks / 2))
            and _integer(row.low_tick) <= _integer(row.high_tick)
            and level == (row.high_tick if d == 1 else row.low_tick),
            "frozen range level, band or risk",
        )
        _require(pd.isna(row.predicted_gross) or isfinite(row.predicted_gross), "infinite forecast")
        distance = d * (mark - level)
        _require(abs(distance) >= b, "undecided response")
        side = d if distance > 0 else -d
        approved = pd.notna(row.predicted_gross) and row.predicted_gross > 3.72 + 1e-12
        _check(row, rule=side, full_side=side, base_side=side if approved else 0)
    if mirror:
        scores = scores.assign(full_side=-scores.full_side, base_side=0)
    verify(days, events, paths, scores, ledger, daily, accounts, horizon=1800, deterministic=True)
