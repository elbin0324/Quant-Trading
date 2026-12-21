"""Attribute V24's one-MES exit comparison. Read only released V24 observations."""

import json
from pathlib import Path

import pandas as pd

from .m24_stats import KEY, PRIMARY, _panel

START, FLOOR, DAILY, LIMIT = 3_000_000, 2_000_000, 30_000, 12_000
FEES = {6: 372, 12: 622}


def _require(ok, message):
    if not ok:
        raise ValueError("V24 attribution: " + message)


def _read(home, stem):
    return pd.read_csv(home / (stem + ".csv.gz"), low_memory=False)


def _orders(home, days):
    """Use the registered review decisions, including calls rejected by both books."""
    reviews = _read(home, "reviews")
    proposals = _panel(days, reviews[reviews.date >= days[0]], _read(home, "actions"))
    paths = _read(home, "paths").rename(columns={"side": "d"})
    hold = ["entry", "entry_s", "entry_gap", "trail_exit", "trail_exit_s", "trail_gap"]
    flat = ["flat_exit", "flat_exit_s", "flat_gap"]
    a = proposals.merge(reviews[KEY + flat], on=KEY, validate="1:1")
    a = a.merge(paths[KEY + ["d"] + hold], on=KEY + ["d"], validate="1:1")
    _require(len(a) == len(proposals), "missing outward path")
    for name, leg in (("hold", "trail"), ("flat", "flat")):
        t = a[leg + "_exit_s"]
        price = a[leg + "_exit"]
        gross = 125 * a.d * (price - a.entry)
        _require(
            (a.entry_s >= a.s + a.delay).all()
            and (t >= a.entry_s).all()
            and (t % 1 == 0).all()
            and (price % 1 == 0).all()
            and (gross - a.delay.map(FEES)).eq(a[name + "_net"]).all(),
            "missing or inconsistent " + name + " settlement",
        )
    _require(
        (a.flat_exit_s[a.eligible] >= (a.review_s + a.delay)[a.eligible]).all()
        and a[["entry_gap", "trail_gap", "flat_gap"]].isin([0, 1]).all().all(),
        "invalid review timing or gap flag",
    )
    return a.sort_values(KEY)


def _route(a, *, learned, fresh=False):
    """Replay one contract in decision order. No use of settlement before release."""
    cash = START
    day = None
    rows = []
    for r in a.itertuples(index=False):
        if day != r.date:
            day = r.date
            if fresh:
                cash = START
            opened, release, halt = cash, 0, False
        reserve = 125 * r.r + FEES[r.delay]
        if r.s < release:
            status = "occupied"
        elif halt:
            status = "halt"
        elif cash - reserve < FLOOR:
            status = "floor"
        elif reserve > LIMIT or cash - reserve < opened - DAILY:
            status = "loss_budget"
        else:
            status = "sent"
        if status != "sent":
            rows.append((status, 0, None, None, None, None))
            continue
        close = learned and r.flatten
        release = r.flat_exit_s if close else r.trail_exit_s
        halt = r.entry_gap or (r.flat_gap if close else r.trail_gap)
        net = r.learned_net if learned else r.hold_net
        cash += net
        rows.append((status, 1, reserve, release, net, cash))
    cols = ["status", "qty", "risk_cents", "release_s", "net_cents", "balance_cents"]
    return pd.DataFrame(rows, columns=cols, index=a.index)


def _match(actual, expected, label):
    _require(actual.index.equals(expected.index), label + " IDs")
    for k in actual:
        x, y = actual[k], expected[k]
        _require((x.eq(y) | (x.isna() & y.isna())).all(), label + " " + k)


def _verify(a, route, ledger, daily, days, label, *, learned):
    """Check rejected proposals, individual reserves, settlements and idle-day cash."""
    x = pd.concat([a[["date", "s", "d", "r"]], route], axis=1).rename(columns={"d": "side"})
    sent = x.status.eq("sent")
    amend = a.flatten & learned
    x["cost_cents"] = a.delay.map(FEES).where(sent)
    x["gross_cents"] = x.net_cents + x.cost_cents
    for field in ("entry_s", "entry"):
        x[field] = a[field].where(sent)
    for field in ("exit_s", "exit"):
        x[field] = a["trail_" + field].where(~amend, a["flat_" + field]).where(sent)
    _match(x.set_index(["date", "s"]), ledger.set_index(["date", "s"]).sort_index(), label)
    cols = ["qty", "gross_cents", "cost_cents", "net_cents"]
    totals = x.groupby("date")[cols].sum().reindex(days, fill_value=0)
    totals["balance_cents"] = START + totals.net_cents.cumsum()
    _match(totals.rename(columns={"qty": "n"}), daily.set_index("date").sort_index(), label)


def _bridge(a, hold, learned, dates, fee):
    """Change the exits on the old list first. Value both membership changes at new exits."""

    def totals(rows, value="learned_net"):
        net = int(rows[value].sum())
        cost = len(rows) * fee
        return dict(
            n=len(rows),
            eligible=int(rows.eligible.sum()),
            flatten=int(rows.flatten.sum()),
            net_cents=net,
            cost_cents=cost,
            gross_cents=net + cost,
        )

    def book(route, value):
        sent = a[route.status.eq("sent")]
        report = totals(sent, value)
        _require(report["net_cents"] == route.net_cents.sum(), "settlement sum")
        report["routing"] = {k: int(v) for k, v in route.status.value_counts().items()}
        return report

    def changes(mask, rejected):
        selected = a[mask]
        result = totals(selected)
        result["by_status"] = {k: totals(g) for k, g in selected.groupby(rejected.status)}
        return result

    old, new = hold.status.eq("sent"), learned.status.eq("sent")
    before, after = book(hold, "hold_net"), book(learned, "learned_net")
    frozen = totals(a[old])
    frozen["improvement_cents"] = frozen["net_cents"] - before["net_cents"]
    added = changes(new & ~old, hold)
    displaced = changes(old & ~new, learned)
    displaced["original_hold_net_cents"] = int(a.loc[old & ~new, "hold_net"].sum())
    reroute = added["net_cents"] - displaced["net_cents"]
    delta = after["net_cents"] - before["net_cents"]
    _require(frozen["improvement_cents"] + reroute == delta, "cash identity")
    return dict(
        dates=dates,
        proposals=len(a),
        hold=before,
        learned=after,
        common=int((old & new).sum()),
        frozen=frozen,
        added=added,
        displaced=displaced,
        rerouting_cents=reroute,
        delta_cents=delta,
    )


def _timing(a, hold, learned, days, fee):
    """Keep both books continuous. Partition by session year and first floor rejection."""
    first = {}
    for label, route in (("hold", hold), ("learned", learned)):
        blocked = a.loc[route.status.eq("floor"), "date"]
        first[label] = blocked.min() if len(blocked) else None
    cutoff = min((d for d in first.values() if d), default=None)
    earlier = [d for d in days if not cutoff or d < cutoff]
    keep = a.date.isin(earlier)
    prefix = _bridge(a[keep], hold[keep], learned[keep], len(earlier), fee)
    by_year = {}
    for year in sorted({d[:4] for d in days}):
        use = a.date.str.startswith(year)
        n = sum(d.startswith(year) for d in days)
        part = _bridge(a[use], hold[use], learned[use], n, fee)
        by_year[year] = dict(
            dates=n,
            hold_n=part["hold"]["n"],
            learned_n=part["learned"]["n"],
            improvement_cents=part["frozen"]["improvement_cents"],
            added=part["added"]["by_status"],
            displaced=part["displaced"]["by_status"],
            delta_cents=part["delta_cents"],
        )
    return dict(
        first_floor=first, pair_cutoff_exclusive=cutoff, pair_pre_floor=prefix, by_year=by_year
    )


def audit(home=Path("artifacts/model24")):
    """Return JSON-ready continuous, pre-floor and fresh-session comparisons in USD cents."""
    home = Path(home)
    stats = json.loads((home / "stats.json").read_text())

    def primary(stem):
        frame = _read(home, stem)
        return frame[frame.policy == PRIMARY]

    published = [(primary(p + "ledger"), primary(p + "daily")) for p in ("hold_", "")]
    days = sorted(published[0][1].date.unique())
    _require(
        (len(days), days[0], days[-1]) == (stats["dates"], stats["start"], stats["end"]),
        "calendar",
    )
    orders = _orders(home, days)
    scenarios = {}
    for delay, fee in FEES.items():
        a = orders[orders.delay == delay]
        hold, learned = [_route(a, learned=flag) for flag in (False, True)]
        for route, (ledger, daily), label in zip((hold, learned), published, ("hold", "learned")):
            _verify(
                a,
                route,
                ledger[ledger.scenario == delay],
                daily[daily.scenario == delay],
                days,
                f"{label} at {delay}s",
                learned=label == "learned",
            )
        full = _bridge(a, hold, learned, len(days), fee)
        frozen = full["frozen"]
        ref = stats["frozen_hold"][str(delay)]
        _require(
            ref["available"]
            and all(frozen[k] == ref[k] for k in ("n", "eligible", "flatten"))
            and frozen["net_cents"] == round(100 * ref["learned_net"])
            and frozen["improvement_cents"] == round(100 * ref["net"])
            and full["rerouting_cents"] == round(100 * ref["rerouting_net"]),
            "frozen comparison",
        )
        # Preserve V24's original four-book cutoff, even when a third book hit it first.
        prefix = stats["pre_floor"][str(delay)]
        end = prefix["cutoff_exclusive"]
        n = days.index(end) if end else len(days)
        keep = a.date.isin(days[:n])
        early = _bridge(a[keep], hold[keep], learned[keep], n, fee)
        for key, name in (("hold", "hold_dynamic"), ("learned", PRIMARY)):
            source = prefix["books"][name]
            _require(
                n == prefix["dates"]
                and "floor" not in early[key]["routing"]
                and early[key]["n"] == source["n"]
                and early[key]["net_cents"] == round(100 * source["net"]),
                "pre-floor comparison",
            )
        fresh = [_route(a, learned=flag, fresh=True) for flag in (False, True)]
        scenarios[str(delay)] = dict(
            fee_cents=fee,
            continuous=full,
            cutoff_exclusive=end,
            pre_floor=early,
            fresh_session=_bridge(a, *fresh, len(days), fee),
            **_timing(a, hold, learned, days, fee),
        )
    return dict(
        scope="V24 one-MES attribution only. Fresh sessions are separate diagnostics.",
        dates=len(days),
        start=days[0],
        end=days[-1],
        scenarios=scenarios,
    )


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
