"""Re-fund the entire strategy on reordered blocks of actual opportunities.

Draw blocks with replacement. Hold all clock-level signals and associated order
paths fixed. Change only the order of the months and their multiplicities, and
rerun the account including declined entries, expenses and financing constraints.
This experiment conditions on the realized learning path.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..m28.execution import replay
from ..m28.execution.native import kernel, market_arrays
from ..m28.suite import CHECKS
from ..m28.tape import load
from .capital import PROFILES


def draw_blocks(nmonths, n, block=3, seed=2908):
    if nmonths < block or block <= 0 or n < 1:
        raise ValueError("invalid number of blocks")
    rng = np.random.default_rng(seed)
    starts = rng.integers(nmonths, size=(n, (nmonths + block - 1) // block))
    return ((starts[..., None] + np.arange(block)) % nmonths).reshape(n, -1)[:, :nmonths]


class Fund:
    """Re-enter the original kernel with the exact same market tapes."""

    def __init__(self, data, orders, controls, start, end):
        dates = data["dates"]
        self.bars, self.valid = market_arrays(data)
        if len(dates) != len(self.bars) or not (np.diff(dates) > 0).all():
            raise ValueError("misaligned dates")
        self.controls = replay._control_matrix(controls, len(dates))
        _, self.plan = replay._plans(orders, len(dates))
        self.fn = kernel("account", "DDBDiDDDDIiLID", "account_v3")
        self.samples = replay._sample_arrays(None, len(dates))
        self.months = np.unique(dates[(dates >= start) & (dates <= end)] // 100)
        months = dates[self.plan[:, 0].astype(int)] // 100
        self.parts = [np.flatnonzero(months == m) for m in self.months]
        if sum(map(len, self.parts)) != len(self.plan):
            raise ValueError("orders outside evaluation dates")
        if (
            any(self.plan[:, i].any() for i in [6, 7, 8, 9])
            or (self.plan[:, 5] != 1).any()
            or self.controls[:, :, 4:].any()
        ):
            raise ValueError("this replay expects one stop, no profit ladder or stop amendments")
        # Each observed day is a new account session. Source rows within each
        # month are already chronological. In a sparse month with only one
        # day of proposals, insert an impossible late request on a different
        # day to reset intraday controls even if the month repeats itself.
        for i, part in enumerate(self.parts):
            if len(part) and self.plan[part[0], 0] == self.plan[part[-1], 0]:
                sentinel = self.plan[part[0]].copy()
                sentinel[0] = (int(sentinel[0]) + 1) % len(dates)
                sentinel[1] = 389
                self.parts[i] = np.r_[part, len(self.plan)]
                self.plan = np.vstack([self.plan, sentinel])

    def path(self, months, cfg):
        indexes = np.concatenate([self.parts[k] for k in months])
        plan = self.plan[indexes]
        n = len(plan)
        rows = np.full((n, len(replay._ROW)), np.nan)
        ledger = np.empty((n, 4, len(replay._FILL)))
        self.fn(
            cfg.array(),
            self.bars,
            self.valid,
            plan,
            n,
            self.controls,
            rows,
            ledger,
            np.empty((max(1, n) * 390, 3)),
            np.zeros(1, np.int32),
            *self.samples,
        )

        def field(key):
            return rows[:, replay._ROW.index(key)]

        status = field("status")
        if np.any(status == replay._STATUS.index("unresolved")):
            raise ValueError("unresolved")
        filled = status == replay._STATUS.index("filled")
        if not filled.any():
            return cfg.cash, 0.0, 0, False, False, False, False
        cash = field("cash_before")[filled]
        equity = field("equity")[filled]
        low = cash + field("min_mark")[filled]
        high = cash + field("max_mark")[filled]
        dd = np.maximum(
            np.maximum.accumulate(np.r_[cfg.cash, high])[:-1] - low, field("mark_dd")[filled]
        )
        last = np.flatnonzero(filled)[-1]
        stalled = bool(
            (status[last + 1 :] == replay._STATUS.index("unfunded")).any()
            and equity[-1] < cfg.floor + 10
        )
        halt = stalled or bool(
            field("floor_hit")[filled].any() or field("margin_hit")[filled].any()
        )
        return (
            equity[-1],
            dd.max(),
            len(equity),
            halt,
            low.min() < 0.5 * cfg.cash,
            equity.max() >= 1e6,
            low.min() < 25000,
        )


def prepare(data, folder, which):
    proposals = pd.read_csv(
        folder / ("opportunities.csv.gz" if which == "primary" else "combined_proposals.csv.gz"),
        float_precision="round_trip",
    )
    changes = pd.read_csv(folder / "changes.csv.gz")
    # Use full-precision stop estimates for correct penny rounding. They depend
    # on raw historical bars rather than forecasts or learned weights.
    from ..m28.learning import make_panel

    p = make_panel(data, labels=False)
    d = proposals.day.to_numpy()
    k = np.searchsorted(p.times, proposals.t.to_numpy())
    np.testing.assert_allclose(proposals.risk, p.risk[d, k], rtol=1e-9)
    proposals["risk"] = p.risk[d, k]
    controls = {}
    for sign, key in ((1, "exit_short"), (-1, "exit_long")):
        a = np.zeros_like(data["valid"])
        df = changes[changes.side == sign]
        a[df.day.values, df.t.values] = True
        controls[key] = a
    daily = pd.read_csv(folder / which / "normal" / "daily.csv")
    return Fund(data, proposals, controls, daily.date.iloc[0], daily.date.iloc[-1])


DEFAULT_PROFILES = {
    "primary": ("fixed150", "below_two", "three", "three_wide_no25"),
    "combined": ("fixed150", "three"),
}


def run(data_path, folder, out, n=1000, which="primary", profiles=None):
    if which not in DEFAULT_PROFILES:
        raise ValueError(f"unknown policy {which!r}")
    if profiles is None:
        profiles = DEFAULT_PROFILES[which]
    if not profiles or any(name not in PROFILES for name in profiles):
        raise ValueError(f"invalid funding profiles {profiles!r}")
    summary = pd.read_csv(folder / "summary.csv")
    keys = {
        name: which if name == "fixed150" else (name if which == "primary" else which + "_" + name)
        for name in profiles
    }
    for key in keys.values():
        for case in ("normal", "stress"):
            if ((summary.name == key) & (summary.scenario == case)).sum() != 1:
                raise ValueError(f"expected one reference row for {key}/{case}")
    data = load(data_path)
    fund = prepare(data, folder, which)
    draws = draw_blocks(len(fund.months), n)
    results = []
    out.mkdir(exist_ok=True, parents=True)
    for name in profiles:
        for case in ("normal", "stress"):
            cfg = replace(PROFILES[name], **CHECKS[case])
            original = fund.path(np.arange(len(fund.months)), cfg)
            key = keys[name]
            row = summary.loc[(summary.name == key) & (summary.scenario == case)].iloc[0]
            np.testing.assert_allclose(
                original[:3], [row.ending_equity, row.marked_dd, row.trades], atol=0.001, rtol=0.0
            )
            paths = np.array([fund.path(ids, cfg) for ids in draws])
            frame = pd.DataFrame(
                paths, columns=["end", "dd", "count", "halt", "half", "million", "below25"]
            )
            frame.to_csv(out / f"{which}_{name}_{case}.csv.gz", index=False)
            z = dict(
                name=key,
                scenario=case,
                n=n,
                original=round(original[0], 2),
                q05=round(frame.end.quantile(0.05), 2),
                median=round(frame.end.median(), 2),
                q95=round(frame.end.quantile(0.95), 2),
                worst5dd=round(frame.dd.quantile(0.95), 2),
                loss=int((frame.end < cfg.cash).sum()),
                **{key: int(frame[key].sum()) for key in ["halt", "half", "million", "below25"]},
            )
            results.append(z)
            print(z, flush=True)
            pd.DataFrame(results).to_csv(out / f"{which}_resample.csv", index=False)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("data_path", type=Path)
    a.add_argument("folder", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--which", choices=["primary", "combined"], default="primary")
    a.add_argument("--n", type=int, default=1000)
    a.add_argument("--profiles", nargs="+", choices=sorted(PROFILES))
    run(**vars(a.parse_args()))
