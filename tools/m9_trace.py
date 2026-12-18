"""Diagnostic shapes for the same three-contract entry under different exits."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m5_panel import dump
from tools import m8_risk as risk
from tools import m9_protect as protect
from tools.m9_ladder import MODES


def sample(time, move, stop, last):
    """Preserve intrabucket extremes, the last protected mark and the exact exit."""
    if not len(time) or not 0 <= last < len(time) or not (len(time) == len(stop) == len(move)):
        raise ValueError("Trace endpoints")
    indices = {0, len(move) - 1, last}
    for sub in np.array_split(np.arange(len(move)), min(len(move), 30)):
        indices.update([sub[np.argmin(move[sub])], sub[np.argmax(move[sub])]])
    return [
        [int(time[i]), round(100 * move[i]), round(100 * stop[i]) if i <= last else None]
        for i in sorted(indices)
    ]


def traces(data, tape):
    from tools.m9_partial import lock_points

    result = {}
    for day, group in data.groupby("date"):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for idx, signals in group.groupby("idx"):
            ref = signals.loc[signals.policy.eq("runners")].iloc[0]
            if ref.reason in ("unresolved", "cancel", "gap"):
                continue
            if (
                len(signals) != len(MODES)
                or not (
                    signals.entry.eq(ref.entry)
                    & signals.entry_s.eq(ref.entry_s)
                    & signals.pts.eq(ref.pts)
                ).all()
            ):
                raise ValueError("Mismatched trace entry")
            delay, fee = risk.SCENARIOS[ref.scenario]
            controls = protect.paths(t, p, ref, delay, fee)
            if controls["runners"]["net"] != ref.net:
                raise ValueError("Runner reconciliation")
            net = {r.policy: round(r.net * 100) for r in signals.itertuples()}
            net.update(
                {"plain_" + k: round(v["net"] * 100) for k, v in controls.items() if k != "runners"}
            )
            a, b = t.searchsorted([ref.entry_s, ref.exit_s])
            time = t[a : b + 1] - ref.entry_s
            move = (p[a : b + 1] - ref.entry) * ref.side
            peak = np.maximum.accumulate(move)
            stop = np.where(peak >= ref.pts, np.maximum(lock_points(fee), peak - ref.pts), -ref.pts)
            hits = np.flatnonzero(move <= stop)
            trigger = int(hits[0]) if len(hits) else len(move) - 1
            trail = controls["trail"]
            actual = int(trail["exit_s"] - ref.entry_s)
            end = int(time.searchsorted(actual))
            if (
                end > len(move) - 1
                or time[end] != actual
                or (trail["reason"] == "trail" and time[trigger] + delay // 2 > actual)
            ):
                raise ValueError(
                    ("Inconsistent stop clock", idx, trail["reason"], time[trigger], actual)
                )
            result[str(idx)] = dict(
                net=net,
                path=sample(time, move / ref.pts, stop / ref.pts, trigger),
                exit=[actual, round(100 * move[end] / ref.pts)],
            )
    return result


def run(folder=Path("artifacts/model9"), tape=Path("data/m2")):
    data = pd.read_csv(folder / "ladder.csv.gz", low_memory=False)
    rows = data[(data.prior == 1) | (data.refit == 1)]
    dump(
        folder / "trace.json",
        {sc: traces(rows[rows.scenario == sc], tape) for sc in risk.SCENARIOS},
    )


if __name__ == "__main__":
    run()
