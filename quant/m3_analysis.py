"""Retrospective Markdown diagnostics on completed active Model 3 trades."""

from collections import Counter
from statistics import fmean, median

from .m2_sim import USD
from .m3_exits import TICK

REASONS = ("target", "stop", "time", "gap")


def _usd(value):
    cents = round(100 * value)
    return f"{cents / 100:,.2f}".replace("-", "−")


def _plans(trades):
    yield (
        "Hold is the median time in seconds from fill to exit. Favorable and adverse "
        "moves are the mean best and worst excursions in points from entry. The drop "
        "from peak includes any loss below entry. A limit exit counts only its fill."
    )
    yield ""
    yield (
        "| Plan | Fills | Target / stop / time / gap | Hold | Favorable | Adverse "
        "| Peak to exit | Net USD per fill |"
    )
    yield "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
    for plan in sorted({t["plan"] for t in trades}):
        rows = [t for t in trades if t["plan"] == plan]
        count = Counter(t["reason"] for t in rows)
        mix = " / ".join(f"{count[r]:,}" for r in REASONS)
        hold = median(t["hold_s"] for t in rows)
        moves = " | ".join(
            f"{fmean(t[k] for t in rows):.2f}" for k in ("mfe_pts", "mae_pts", "giveback_pts")
        )
        net = _usd(fmean(t["net"] for t in rows))
        yield f"| {plan.title()} | {len(rows):,} | {mix} | {hold:g} | {moves} | {net} |"


def _questions(trades):
    n = len(trades)
    slip = [t["entry_slip_pts"] for t in trades]
    past_stop = sum((t["entry"] - t["stop"]) * t["side"] <= 0 for t in trades)
    past_tp = sum((t["target"] - t["entry"]) * t["side"] <= 0 for t in trades)
    wait = ""
    if all("s" in t for t in trades):
        seconds = median(t["entry_s"] - t["s"] for t in trades)
        wait = f"The median wait was {seconds:g} seconds. "
    yield (
        f"**How much did price move before entry?** {wait}{sum(d > 0 for d in slip):,} of {n:,} fills "
        f"were worse than the signal price. Mean signed slippage was {fmean(slip):+.2f} "
        f"points, positive for worse fills. At entry, {past_stop:,} were at or beyond "
        f"the stop and {past_tp:,} at or beyond the target."
    )
    losses = [t for t in trades if t["net"] < 0]
    peaks = [t for t in losses if t["mfe_pts"] * USD > t["cost"]]
    if losses:
        when = ""
        if peaks:
            seconds = median(t["mfe_s"] for t in peaks)
            when = f" Their first peak came a median {seconds:g} seconds after entry."
        yield (
            f"**Did gains disappear?** {len(peaks):,} of {len(losses):,} losing trades "
            f"showed a favorable move worth more than the round-trip cost.{when}"
        )
    missed = [
        t
        for t in trades
        if t["reason"] in ("stop", "time") and (t["target"] - t["entry"]) * t["side"] > 0
    ]
    if missed:
        near = [t for t in missed if t["mfe_pts"] >= 0.75 * (t["target"] - t["entry"]) * t["side"]]
        touch = sum(t["mfe_pts"] >= (t["target"] - t["entry"]) * t["side"] for t in near)
        yield (
            f"**How close were missed targets?** Among {len(missed):,} stop or time exits "
            f"with the target ahead at entry, {len(near):,} covered at least 75% of the "
            f"distance and {touch:,} reached the target price without a target fill. "
            "The limit requires another tick and a pending stop takes priority."
        )
    stops = [t for t in trades if t["reason"] == "stop"]
    if stops:
        overshoot = [(t["stop"] - t["exit"]) * t["side"] for t in stops]
        over = sum(-t["gross"] > t["risk_pts"] * USD for t in stops)
        yield (
            f"**How far did stops slip?** {sum(d > 0 for d in overshoot):,} of {len(stops):,} "
            f"filled worse than the stop. Mean signed slippage was {fmean(overshoot):+.2f} "
            f"points. Gross loss exceeded planned risk on {over:,} of these trades."
        )


def _after(trades):
    yield "### What happened after the exit?"
    yield ""
    yield (
        "Moves start at the exit fill in the original direction. R is the planned "
        "stop distance. Count only uninterrupted windows. Both extremes can occur "
        "in one window and these totals cannot establish which came first."
    )
    yield ""
    yield (
        "| Exit | Next | Complete / exits | Median favorable pts | Median adverse pts "
        "| Reached +1R | Reached −1R |"
    )
    yield "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"
    for reason in REASONS:
        rows = [t for t in trades if t["reason"] == reason]
        if not rows:
            continue
        for seconds in (60, 300):
            fe, ae = f"post{seconds}_mfe_pts", f"post{seconds}_mae_pts"
            sample = [t for t in rows if t.get(fe) is not None and t.get(ae) is not None]
            values = []
            if sample:
                values.extend(f"{median(t[key] for t in sample):.2f}" for key in (fe, ae))
                values.extend(
                    f"{sum(t[key] >= t['risk_pts'] for t in sample):,}" for key in (fe, ae)
                )
            data = " | ".join(values or ["—"] * 4)
            coverage = f"{len(sample):,} / {len(rows):,}"
            yield f"| {reason.title()} | {seconds // 60} min | {coverage} | {data} |"
    losses = [
        t
        for t in trades
        if t["reason"] == "stop"
        and t["net"] < 0
        and (t["target"] - t["exit"]) * t["side"] > 0
        and t.get("post300_mfe_pts") is not None
        and t.get("post300_mae_pts") is not None
    ]
    if losses:
        recover = sum(t["post300_mfe_pts"] * USD >= -t["net"] for t in losses)
        tp = sum(
            t["post300_mfe_pts"] >= (t["target"] - t["exit"]) * t["side"] + TICK for t in losses
        )
        yield ""
        yield (
            f"Among losing stop exits, {len(losses):,} had five minutes of coverage "
            f"with the target still ahead. Price moved enough to cover the loss in "
            f"{recover:,} cases and traded at least one tick through the original target "
            f"in {tp:,}. These counts cannot establish executable exits."
        )


def _matched(t):
    a = t.get("alternate")
    return (
        a is not None
        and a.get("reason") in REASONS
        and a.get("net") is not None
        and ("plan" not in a or a["plan"] == ("quick" if t["plan"] == "structure" else "structure"))
        and a.get("entry_s") == t["entry_s"]
        and a.get("entry") == t["entry"]
        and all(k not in a or a[k] == t[k] for k in ("date", "side", "family"))
    )


def _pairs(trades):
    yield "### Would the other exit plan have helped?"
    yield ""
    paired = [t for t in trades if _matched(t)]
    if not paired:
        yield "No entry had two completed plans with the same fill time and price."
        return
    yield (
        "Compare total net USD only where both plans closed after the same entry "
        "time and price. Switching exits could change later eligibility, so these "
        "fixed entries do not simulate a second portfolio."
    )
    yield ""
    yield "| Family | Pairs / fills | Quick | Structure | Chosen | Chosen minus other |"
    yield "| --- | ---: | ---: | ---: | ---: | ---: |"
    families = sorted({t["family"] for t in trades})
    for family in families + ([None] if len(families) > 1 else []):
        rows = [t for t in paired if family is None or t["family"] == family]
        count = sum(family is None or t["family"] == family for t in trades)
        values = []
        if rows:
            for plan in ("quick", "structure"):
                values.append(
                    sum((t if t["plan"] == plan else t["alternate"])["net"] for t in rows)
                )
            chosen = sum(t["net"] for t in rows)
            other = sum(t["alternate"]["net"] for t in rows)
            values.extend((chosen, chosen - other))
        data = " | ".join(map(_usd, values)) if values else "— | — | — | —"
        yield f"| {(family or 'all').title()} | {len(rows):,} / {count:,} | {data} |"
    win = sum(t["net"] > t["alternate"]["net"] for t in paired)
    tie = sum(t["net"] == t["alternate"]["net"] for t in paired)
    yield ""
    yield (
        f"Among paired entries, the chosen plan earned more on {win:,}, "
        f"the same on {tie:,} and less on {len(paired) - win - tie:,}."
    )


def exits(trades):
    """Summarize a single active ledger. Pass completed fills only."""
    heading = "## How did the active trades exit?"
    if not trades:
        return heading + "\n\nThere were no completed active trades."
    if any(t["reason"] not in REASONS or t["plan"] not in ("quick", "structure") for t in trades):
        raise ValueError("Expected completed Model 3 trades")
    return "\n\n".join(
        (
            heading,
            "\n".join(_plans(trades)),
            *_questions(trades),
            "\n".join(_after(trades)),
            "\n".join(_pairs(trades)),
        )
    )
