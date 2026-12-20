"""Compare committed first-crossing and deadline exits at the same V15 contacts."""

from collections import Counter

from .m18_basis import CASES, FEES, HORIZON, TICK

FIELDS = (
    "date",
    "s",
    "d",
    "delay",
    "selected",
    "exact",
    "entry_s",
    "entry_ticks",
    "early_s",
    "early_ticks",
    "early_reason",
    "fixed_s",
    "fixed_ticks",
    "fixed_reason",
    "kind",
    "early_gross",
    "fixed_gross",
)


def selected(events):
    """Reserve the whole window even for a canceled order or an early exit."""
    free = {}
    take = set()
    for date, s, d in sorted(events):
        if s >= free.get(date, 0):
            take.add((date, s, d))
            free[date] = s + HORIZON
    return take


def kind(row, delay):
    if not row["trigger"] or float(row["trigger"]) + delay >= int(row["s"]) + HORIZON:
        return "deadline"
    return "target" if int(row["d"]) == float(row["rule"]) else "stop"


def gross(d, entry, mark, reason):
    if reason == "cancel":
        if entry is not None or mark is not None:
            raise ValueError("Canceled order has a price")
        return 0.0
    if entry is None:
        raise ValueError("Missing entry")
    if reason == "unresolved" and mark is None:
        return None
    if reason not in ("time", "gap") or mark is None:
        raise ValueError("Unknown exit disposition")
    return TICK * d * (mark - entry) / 100


def decode(raw):
    strings = {"date", "kind", "early_reason", "fixed_reason"}
    row = {}
    if set(raw) != set(FIELDS):
        raise ValueError("Unexpected pilot fields")
    for k, v in raw.items():
        row[k] = (
            v if k in strings else (float(v) if k.endswith("_gross") else int(v)) if v else None
        )
    return row


def validate(rows, pilot, basis):
    chosen = selected(list(pilot))
    expected = [(*event, delay) for event in sorted(pilot) for delay in FEES]
    if [(r["date"], r["s"], r["d"], r["delay"]) for r in rows] != expected or set(expected) != set(
        basis
    ):
        raise ValueError("Mismatched pilot clocks")
    release = {}
    for r in rows:
        date, s, d, delay = (r[k] for k in ("date", "s", "d", "delay"))
        key = date, s, d
        prior = pilot[key]
        paired = basis[(*key, delay)]
        pre = "n_" if delay == 6 else "z_"
        if (
            r["selected"] != int(key in chosen)
            or r["exact"] != int(paired["basis_gross"] is not None)
            or r["kind"] != kind(prior, delay)
            or r["early_reason"] != prior[pre + "split_reason"]
        ):
            raise ValueError("Changed contact status or selection")
        for label, field in (("entry", "entry"), ("early", "split")):
            stamp = prior[pre + field + "_s"]
            price = prior[pre + field]
            if r[label + "_s"] != (int(float(stamp)) if stamp else None):
                raise ValueError("Pilot event time mismatch")
            ticks = (float(price) - float(prior["visit"])) * 4 if price else None
            if r[label + "_ticks"] != ticks:
                raise ValueError("Pilot mark mismatch")
        for label in ("early", "fixed"):
            result = gross(d, r["entry_ticks"], r[label + "_ticks"], r[label + "_reason"])
            if result != r[label + "_gross"]:
                raise ValueError("Gross mismatch")
            if r["entry_s"] is not None and r[label + "_s"] < r["entry_s"]:
                raise ValueError("Exit before entry")
        if r["fixed_reason"] == "time":
            if r["fixed_s"] < s + HORIZON:
                raise ValueError("Premature fixed exit")
            if r["exact"] and (
                r["entry_s"] != s + delay
                or r["fixed_s"] != s + HORIZON
                or r["fixed_gross"] != paired["es_gross"]
            ):
                raise ValueError("Scheduled endpoint pair changed")
        if r["selected"]:
            if s < release.get((date, delay), 0):
                raise ValueError("Late settlement conflicts with reserved windows")
            release[date, delay] = max(r["fixed_s"], r["early_s"])


def summarize(rows, fee, days):
    known = [r for r in rows if r["early_gross"] is not None and r["fixed_gross"] is not None]
    out = dict(n=len(rows), paired=len(known), days=len({r["date"] for r in known}))
    for label in ("early", "fixed"):
        out[label + "_reason"] = dict(Counter(r[label + "_reason"] for r in rows))
        out[label + "_gross"] = sum((r[label + "_gross"] for r in known), 0.0)
        daily = dict.fromkeys(days, 0)
        for r in known:
            charge = 0 if r[label + "_reason"] == "cancel" else fee
            daily[r["date"]] += round(r[label + "_gross"] * 100) - charge
        out[label + "_net"] = sum(daily.values()) / 100
        out[label + "_ex_two"] = sum(sorted(daily.values())[:-2]) / 100
    out["delta"] = round(out["fixed_net"] - out["early_net"], 2)
    return out


def study(rows, pilot, basis, days):
    validate(rows, pilot, basis)
    result = dict(days=days, contacts=len(pilot))
    for mode, (lag, fee) in CASES.items():
        case = result[mode] = dict(delay=lag, fee=fee / 100)
        both = [r for r in rows if r["delay"] == lag]
        for label, block in (("all", both), ("selected", [r for r in both if r["selected"]])):
            case[label] = summarize(block, fee, days)
            prefix = "" if label == "all" else label + "_"
            for match in ("exact", "missing"):
                subset = [r for r in block if bool(r["exact"]) == (match == "exact")]
                case[prefix + match] = summarize(subset, fee, days)
        for category in ("target", "stop", "deadline"):
            case[category] = summarize([r for r in both if r["kind"] == category], fee, days)
    return result
