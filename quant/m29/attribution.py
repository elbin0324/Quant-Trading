"""Reconcile two frozen Model 29 account ledgers without training or changing orders.

Example
    python attribution.py artifacts/model29 paired.json --tape /path/to/all.npz
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

KEY = ["date", "t", "side"]


def usd(value):
    return round(float(value), 2)


def block_interval(months):
    """Paired changes in the same calendar months, circular three-month blocks."""
    values = months.to_numpy()
    n = len(values)
    rng = np.random.default_rng(290430)
    starts = rng.integers(n, size=(20000, (n + 2) // 3, 1))
    idx = (starts + np.arange(3)).reshape(len(starts), -1)[:, :n] % n
    total = values[idx].sum(axis=1)
    return [usd(x) for x in np.percentile(total, [2.5, 97.5])]


def totals(frame):
    return dict(
        n=int(len(frame)),
        gross=usd(frame.gross.sum()),
        friction=usd(frame.friction.sum()),
        fees=usd(frame.fees.sum()),
        net=usd(frame.net.sum()),
    )


def align(stage, case):
    """Match on economic decision identity. Order IDs refer only to their own ledger."""
    proposals = pd.read_csv(stage / "combined_proposals.csv.gz")
    primary = stage / "primary" / case
    combined = stage / "combined" / case
    left = pd.read_csv(primary / "trades.csv.gz").set_index(KEY, verify_integrity=True)
    right = pd.read_csv(combined / "trades.csv.gz")
    chosen = proposals.iloc[right.order_id.to_numpy()]
    for col in ("day", "t", "side"):
        np.testing.assert_array_equal(right[col], chosen[col])
    right = right.join(proposals[["kind", "failure", "cost_est", "spot"]], on="order_id")
    if not right.kind.isin(["model", "auction"]).all():
        raise ValueError("Missing trade origin")
    right = right.set_index(KEY, verify_integrity=True)
    return left, right


def reconcile(stage, case):
    a, b = align(stage, case)
    common = a.index.intersection(b.index)
    old, new = a.loc[common], b.loc[common]
    if not new.kind.eq("model").all():
        raise ValueError("A model order lost tie priority")
    same = ["entry_t", "entry", "risk", "initial_stop", "exit_t", "reason"]
    pd.testing.assert_frame_equal(old[same], new[same], check_dtype=False)
    resized = new.qty.ne(old.qty)
    np.testing.assert_allclose(old.loc[~resized, "net"], new.loc[~resized, "net"], atol=0.005)
    displaced = a.loc[a.index.difference(b.index)]
    additions = b.loc[b.index.difference(a.index)]
    extra = additions[additions.kind == "model"]
    failed = additions[additions.kind == "auction"]
    auction = totals(failed)
    auction["long_net"] = usd(failed.loc[failed.index.get_level_values("side") == 1, "net"].sum())
    auction["wins"] = int((failed.net > 0).sum())
    auction["net_ex_best_five"] = usd(failed.net.sum() - failed.net.nlargest(5).sum())
    # Positive displaced_net is subtracted in the additive change.
    shared = usd((new.net - old.net).sum())
    delta = usd(b.net.sum() - a.net.sum())
    expected = shared + auction["net"] + extra.net.sum() - displaced.net.sum()
    np.testing.assert_allclose(delta, expected, atol=0.005)
    dates = []
    for name, frame in (("primary", a), ("combined", b)):
        daily = pd.read_csv(stage / name / case / "daily.csv").set_index(
            "date", verify_integrity=True
        )
        reformed = frame.net.groupby(level="date").sum().reindex(daily.index, fill_value=0.0)
        np.testing.assert_allclose(reformed, daily.net, atol=0.005)
        dates.append(daily.net)
    earlier, later = dates
    pd.testing.assert_index_equal(earlier.index, later.index)
    path = later - earlier
    np.testing.assert_allclose(path.sum(), delta, atol=0.005)
    months = path.groupby(path.index // 100).sum()
    return dict(
        days=len(path),
        primary=totals(a),
        combined=totals(b),
        net_change=delta,
        shared=len(common),
        resized=int(resized.sum()),
        shared_net_change=shared,
        added_auction=auction,
        added_model=totals(extra),
        displaced_primary=totals(displaced),
        positive_months=int((months > 0.005).sum()),
        months=len(months),
        paired_block_interval=block_interval(months),
        change_ex_best_five_days=usd(delta - path.nlargest(5).sum()),
        annual_change={
            str(year): usd(v) for year, v in path.groupby(path.index // 10000).sum().items()
        },
    )


def clock(t):
    minute = 570 + int(t)
    return f"{minute // 60:02d}:{minute % 60:02d}"


def transaction(stage, source, trade):
    fills = pd.read_csv(stage / source / "normal" / "fills.csv.gz")
    legs = fills.loc[fills.order_id.eq(trade.order_id)]
    if len(legs) != 2:
        raise ValueError("Expected two legs for example")
    entry, exit_leg = legs.iloc[0], legs.iloc[1]
    np.testing.assert_allclose(legs.net.sum(), trade.net, atol=0.005)
    return dict(
        date=int(trade.date),
        decision_ET=clock(trade.t + 1),
        side=int(trade.side),
        shares=int(trade.qty),
        risk_per_share=round(float(trade.risk), 6),
        entry_ET=clock(entry.minute),
        fill=usd(entry.price),
        protective_stop=usd(trade.initial_stop),
        exit_minute_ET=clock(exit_leg.minute),
        exit_price=usd(exit_leg.price),
        reason=exit_leg.reason,
        fees=usd(trade.fees),
        impact=usd(trade.friction),
        net=usd(trade.net),
    )


def examples(stage, tape=None):
    """Use the first funded primary and first funded auction, irrespective of results."""
    a, b = align(stage, "normal")
    primary = a.reset_index().iloc[0]
    first = b.loc[b.kind.eq("auction")].reset_index().iloc[0]
    rationale = pd.read_csv(stage / "rationale.csv.gz").set_index("order_id").loc[primary.order_id]
    reason = rationale[
        [
            "spot",
            "level",
            "pivot",
            "width",
            "reaction",
            "prior_reaction",
            "tests",
            "score",
            "score_zones",
            "score_memory",
            "peer_effect",
            "adjusted",
            "cost",
            "previous_5",
            "previous_10",
        ]
    ].to_dict()
    np.testing.assert_allclose(
        reason["score"] + reason["peer_effect"], reason["adjusted"], atol=1e-8
    )
    main = transaction(stage, "primary", primary) | reason
    other = transaction(stage, "combined", first)
    other.update(
        spot=float(first.spot),
        failure=round(float(first.failure), 8),
        cost_per_share=round(float(first.cost_est), 7),
        primary_fills_on_date=int((a.index.get_level_values("date") == first.date).sum()),
    )
    if tape is not None:
        d, t = int(first.day), int(first.t)
        with np.load(tape, allow_pickle=False) as z:
            if z["dates"][d] != first.date or not z["valid"][d, : t + 1].all():
                raise ValueError("Example is not on the supplied tape")
            bars = z["bars"][d, t - 39 : t + 1]
        mid = (bars[:, 0] + bars[:, 3]) / 2
        close, volume = bars[:, 3], bars[:, 4]
        idx = mid[:30].argsort()

        def quantile(order):
            at = np.searchsorted(np.cumsum(volume[order]), volume[:30].sum() * 0.2)
            return float(mid[order[at]])

        lo, hi = quantile(idx), quantile(idx[::-1])
        side = int(first.side)
        edge = lo if side == 1 else hi
        outside = (side * (mid - edge) < 0) & (side * (close - edge) < 0)
        inside = (lo <= mid) & (mid <= hi) & (lo <= close) & (close <= hi)

        def occupancy(condition, ix):
            flag = condition[ix]
            w = volume[ix]
            fraction = float(w[flag].sum() / w.sum())
            return dict(
                minutes=int(flag.sum()),
                shares=int(w[flag].sum()),
                total=int(w.sum()),
                time_share=float(flag.mean()),
                volume_share=round(fraction, 8),
            )

        attempt = occupancy(outside, slice(30, 35))
        back = occupancy(inside, slice(35, 40))
        breadth = min(x[k] for x in (attempt, back) for k in ("time_share", "volume_share"))
        clearance = side * (close[-1] - edge) / first.risk
        score = side * breadth * np.clip(clearance / 0.4, 0, 1) * (lo <= close[-1] <= hi)
        np.testing.assert_allclose(score, first.failure, atol=1e-6)
        other.update(
            reference_ET=[clock(t - 39), clock(t - 10)],
            floor=round(lo, 6),
            ceiling=round(hi, 6),
            first_five=attempt,
            second_five=back,
            inward_R=round(float(clearance), 7),
        )
    return {"first_primary": main, "first_added_auction": other}


def summarize(folder, stages, tape=None):
    report = {
        "definition": "Net change equals shared change plus auction and extra model nets minus displaced primary net.",
        "uncertainty": "Paired monthly changes, 20,000 circular three-month block draws, seed 290430. Percentiles 2.5 and 97.5.",
        "scope": "Separate account starts. History overlaps the shorter stages. The recent stage is the reserved comparison.",
    }
    for stage in stages:
        report[stage] = {case: reconcile(folder / stage, case) for case in ("normal", "stress")}
    if "recent" in stages:
        report["recent_examples"] = examples(folder / "recent", tape)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tape", type=Path)
    parser.add_argument("--stages", nargs="+", default=["recent", "history"])
    args = parser.parse_args()
    result = summarize(args.folder, args.stages, args.tape)
    args.output.write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
