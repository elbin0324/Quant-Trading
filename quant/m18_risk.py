"""Observed ES adverse paths at the frozen V18 pilot entries and exits."""

from .m18_basis import CASES, FEES, TICK
from .m18_hold import selected

ID = ("date", "s", "d", "delay")
EXITS = ("early", "fixed")
FIELDS = ID + tuple(f"{k}_{v}" for k in EXITS for v in ("mae_ticks", "mae_s", "marks"))
TRADE_CENTS = 12000
DAY_CENTS = 30000
DRAWS, SEED = 5000, 4017


def measure(row, tape):
    """Tape values are (ES ticks, MES ticks or None). Do not interpolate gaps."""
    record = {k: row[k] for k in ID}
    contact = tape[row["s"]][0]
    start = row["entry_s"]
    entry = tape[start][0]
    if entry - contact != row["entry_ticks"]:
        raise ValueError("Entry price differs from frozen hold")
    for k in EXITS:
        end = row[k + "_s"]
        if end < start or tape[end][0] - contact != row[k + "_ticks"]:
            raise ValueError("Settlement differs from frozen hold")
        losses = [(t, row["d"] * (entry - tape[t][0])) for t in range(start, end + 1) if t in tape]
        second, worst = max(losses, key=lambda item: item[1])
        record[k + "_mae_ticks"] = worst
        record[k + "_mae_s"] = second
        record[k + "_marks"] = len(losses)
    return record


def validate(days, holds, risks):
    if days != sorted(set(days)) or not days or not holds or len(holds) != len(risks):
        raise ValueError("Mismatched pilot dates or records")
    contacts = sorted({(r["date"], r["s"], r["d"]) for r in holds})
    chosen = selected(contacts)
    keys = [(*e, d) for e in contacts for d in FEES]
    if [tuple(r[k] for k in ID) for r in holds] != keys:
        raise ValueError("Missing or duplicate pilot delays")
    for h, r in zip(holds, risks, strict=True):
        if (
            tuple(r[k] for k in ID) != tuple(h[k] for k in ID)
            or h["date"] not in days
            or h["d"] not in (-1, 1)
            or h["selected"] != int((h["date"], h["s"], h["d"]) in chosen)
        ):
            raise ValueError("Invalid contact or change in selection")
        start = h["entry_s"]
        if start is None or start < h["s"] + h["delay"]:
            raise ValueError("This analysis requires settled delayed entries")
        for k in EXITS:
            end = h[k + "_s"]
            worst, when, count = (r[k + "_" + v] for v in ("mae_ticks", "mae_s", "marks"))
            if (
                h[k + "_reason"] not in ("time", "gap")
                or end is None
                or not start <= when <= end
                or not (1 + int(start != end) <= count <= end - start + 1)
                or (worst == 0) != (when == start)
            ):
                raise ValueError("Invalid observation support or unsettled trade")
            signed = h["d"] * (h[k + "_ticks"] - h["entry_ticks"])
            if (
                h[k + "_gross"] != signed * TICK / 100
                or worst < max(0, -signed)
                or (when == end and worst != -signed)
            ):
                raise ValueError("Inconsistent gross or maximum adverse excursion")
        if (
            h["fixed_s"] < h["early_s"]
            or r["fixed_mae_ticks"] < r["early_mae_ticks"]
            or (
                r["fixed_mae_ticks"] == r["early_mae_ticks"]
                and r["fixed_mae_s"] != r["early_mae_s"]
            )
            or (r["fixed_mae_ticks"] > r["early_mae_ticks"] and r["fixed_mae_s"] <= h["early_s"])
            or not int(h["fixed_s"] > h["early_s"])
            <= r["fixed_marks"] - r["early_marks"]
            <= h["fixed_s"] - h["early_s"]
        ):
            raise ValueError("Deadline path must include the entire early path")


def _means(net, draws):
    import numpy as np

    values = np.array(net, dtype=np.int64)
    sampled = values[draws].sum(axis=1) / (100 * len(values))
    return dict(
        net=sum(net) / 100,
        daily_mean=sum(net) / (100 * len(net)),
        daily_ci=np.quantile(sampled, [0.025, 0.975]).tolist(),
    )


def _side(pairs, days, k, fee, draws=None):
    marks = absent = partial = over = excess = recovered = recovered_net = over_net = 0
    losses, settled = [], []
    balances, deficit, release = (dict.fromkeys(days, 0) for _ in range(3))
    for h, r in pairs:
        date = h["date"]
        missing = h[k + "_s"] - h["entry_s"] + 1 - r[k + "_marks"]
        absent += missing
        marks += r[k + "_marks"]
        partial += int(missing > 0)
        loss = r[k + "_mae_ticks"] * TICK + fee
        net = round(100 * h[k + "_gross"]) - fee
        losses.append(loss)
        settled.append(net)
        if loss > TRADE_CENTS:
            over += 1
            over_net += net
            excess += loss - TRADE_CENTS
            if net > 0:
                recovered += 1
                recovered_net += net
        if draws is not None:
            if h["entry_s"] < release[date]:
                raise ValueError("Overlapping exposures in the reserved subset")
            release[date] = h[k + "_s"]
            deficit[date] = max(deficit[date], loss - balances[date])
            balances[date] += net
    info = dict(
        n=len(pairs),
        marks=marks,
        absent=absent,
        partial=partial,
        worst_mae=max(losses) / 100,
        over=over,
        excess=excess / 100,
        recovered=recovered,
        recovered_net=recovered_net / 100,
        over_net=over_net / 100,
        worst_net=min(settled) / 100,
        net=sum(settled) / 100,
    )
    if draws is not None:
        info.update(_means(list(balances.values()), draws))
        info.update(
            worst_session=max(deficit.values()) / 100,
            sessions_over=sum(v > DAY_CENTS for v in deficit.values()),
            daily={d: dict(net=balances[d] / 100, deficit=deficit[d] / 100) for d in days},
        )
    return info, balances


def study(days, holds, risks):
    import numpy as np

    validate(days, holds, risks)
    draws = np.random.default_rng(SEED).integers(len(days), size=(DRAWS, len(days)))
    report = dict(seed=SEED, draws=DRAWS, days=days)
    for name, (lag, fee) in CASES.items():
        report[name] = {}
        for sample in ("all", "selected"):
            use = sample == "selected"
            pairs = [
                (h, r)
                for h, r in zip(holds, risks, strict=True)
                if r["delay"] == lag and (not use or h["selected"])
            ]
            group = report[name][sample] = {}
            daily = {}
            for k in EXITS:
                group[k], daily[k] = _side(pairs, days, k, fee, draws if use else None)
            if use:
                group["delta"] = _means(
                    [daily["fixed"][d] - daily["early"][d] for d in days], draws
                )
    return report
