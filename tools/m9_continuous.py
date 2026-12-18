"""Join the three historical stages without restarting capital, preserving earlier predictions."""

from pathlib import Path

import pandas as pd

from quant.m5_panel import dump
from quant.m9_three import realized_drawdown
from tools import m8_risk as risk
from tools import m9_partial as pair
from tools.m9_bridge import usd
from tools.m9_ladder import MODES, measure


def summarize(a, dates):
    rows, skips = pair.free_account(a)
    if rows.reason.eq("unresolved").any() or not rows.index.equals(
        a[a.selected.astype(int) & 4 != 0].index
    ):
        raise ValueError("Stage resets affect the refitted account or a fill is missing")
    done = risk.fills(rows)
    best = done.nlargest(2, "net")
    day = risk.daily_pnl(rows, dates)
    months = pd.Series(day, index=[d[:7] for d in dates]).groupby(level=0).sum().round(2)
    info = pair.free_stats(rows, dates)
    info.update(
        pair.detail(rows),
        **skips,
        settlement_drawdown=realized_drawdown(done),
        best_trades=best[["date", "net", "plan", "side", "first_reason", "last_reason"]].to_dict(
            orient="records"
        ),
        without_best_two_trades=usd(done.net.sum() - best.net.sum()),
        net_before_q4_2026=usd(months[months.index < "2026-10"].sum()),
        positive_months=int((months > 0).sum()),
        negative_months=int((months < 0).sum()),
        monthly=months.to_dict(),
        monthly_median=usd(months.median()),
        positive_dates=int((day > 0).sum()),
        largest_day=usd(day.max()),
        fee_break_even=usd(done.gross.sum() / (3 * len(done))) if len(done) else None,
    )
    info["by_exit"] = {
        k: dict(n=len(x), net=usd(x.net.sum())) for k, x in done.groupby("last_reason")
    }
    return info


def run(folder=Path("artifacts/model9")):
    a = pd.read_csv(folder / "ladder.csv.gz", low_memory=False, float_precision="round_trip")
    if a.loc[a.date.str[:4].eq("2021"), "refit"].any():
        raise ValueError("Cold-start year")
    dates = [d for d in risk.CALENDAR if d >= "2022"]
    report = {}
    for sc in risk.SCENARIOS:
        batch = a.loc[a.scenario.eq(sc) & a.refit.eq(1)]
        modes = {k: batch.loc[batch.policy.eq(k)].set_index("idx") for k in MODES}
        result = report[sc] = {}
        for name, cell in modes.items():
            stats = summarize(cell, dates)
            current, skips = pair.free_account(cell)
            refs = {k: pair.free_account(modes[k])[0] for k in ("runners", "ladder")}
            cell = cell.assign(agreement="unknown")
            stats.update(measure(cell, current.assign(agreement="unknown"), skips, dates, refs))
            stats.pop("by_agreement")
            result[name] = stats
    dump(folder / "continuous.json", report)


if __name__ == "__main__":
    run()
