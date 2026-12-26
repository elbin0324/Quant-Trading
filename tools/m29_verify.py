"""Reconstruct interval endpoints and cash totals from the daily ledgers."""

from pathlib import Path

import numpy as np
import pandas as pd

root = Path("artifacts/model29")
out = []
for stage in ("recent", "history"):
    summary = pd.read_csv(root / stage / "summary.csv").set_index(["name", "scenario"])
    for case in ("normal", "stress"):
        for name in ("primary", "combined", "below_two", "three", "combined_three"):
            book = root / stage / name / case
            dy = pd.read_csv(book / "daily.csv")
            f = pd.read_csv(book / "fills.csv.gz")
            row = summary.loc[(name, case)]
            assert f.groupby("order_id").size().eq(2).all()
            assert dy.date.is_monotonic_increasing and dy.date.is_unique
            assert round((f.gross - f.friction - f.fees).sum(), 2) == row.net
            daily = (
                (f.net.groupby(f.date).sum().reindex(dy.date, fill_value=0) * 100)
                .round()
                .astype(int)
            )
            assert np.array_equal((dy.net * 100).round(), daily)
            assert np.array_equal((dy.equity * 100).round(), 3_000_000 + daily.cumsum())
            assert (daily.sum() - daily.nlargest(5).sum()) / 100 == row.loss_minus_top5
            months = daily.groupby(daily.index // 100).agg(["sum", "size"])
            n = len(months)
            assert n % 3 == 0
            starts = np.random.default_rng(2815).integers(0, n, size=(10000, n // 3))
            blocks = sum(np.roll(months.to_numpy(), -i, axis=0) for i in [0, 1, 2])
            net, days = blocks[starts].sum(axis=1).T
            edges = np.round(np.quantile(net / (days * 100), [0.025, 0.975]), 4)
            assert np.array_equal(edges, [row.low_day, row.high_day]), (
                name,
                case,
                stage,
            )
            out.append([stage, name, case, int(row.trades), row.net, *edges])
    for family in ["primary", "combined"]:
        at = root / stage / "resample"
        sims = pd.read_csv(at / (family + "_resample.csv"))
        for r in sims.itertuples():
            file = (
                family
                + "_"
                + ("fixed150" if r.name == family else r.name.replace("combined_", ""))
                + "_"
                + r.scenario
                + ".csv.gz"
            )
            sample = pd.read_csv(at / file)
            assert len(sample) == r.n == 1000
            assert (sample.end < 30_000).sum() == r.loss
            assert all(
                sample[field].sum() == getattr(r, field)
                for field in ("halt", "half", "below25", "million")
            )
            np.testing.assert_allclose(
                sample.end.quantile([0.05, 0.5, 0.95]),
                [r.q05, r.median, r.q95],
                rtol=0,
                atol=0.005001,
            )
            np.testing.assert_allclose(sample.dd.quantile(0.95), r.worst5dd, rtol=0, atol=0.005001)
computed = pd.DataFrame(out, columns=["stage", "name", "case", "trades", "net", "lower", "upper"])
pd.testing.assert_frame_equal(
    computed, pd.read_csv(root / "independent" / "cash_interval_checks.csv"), check_exact=True
)
print(f"Verified {len(computed)} account scenarios, daily balances and resampling summaries.")
