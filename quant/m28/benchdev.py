"""One development run. Trading history after 2021 is intentionally inaccessible."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .bench import BENCH, bands, base_state
from .execution import Config, simulate
from .tape import load


def stats(r, lo=2015):
    d = r.daily.loc[r.daily.date >= lo * 10000]
    t = r.trades
    return dict(
        trades=len(t),
        rate=round(len(t) / len(d), 2),
        active=round((d.trades > 0).mean(), 2),
        pf=round(t.net.clip(lower=0).sum() / max(1.0, -t.net.clip(upper=0).sum()), 2),
        net=round(d.net.sum()),
        dd=round(d.marked_drawdown.max()),
        sharpe=round(d.net.mean() / max(d.net.std(), 1e-7) * np.sqrt(252), 2),
        gross=round(d.gross.sum()),
        no5=round(d.net.sum() - d.net.nlargest(5).sum()),
        **{str(y): int(round(v)) for y, v in d.net.groupby(d.date // 10000).sum().items()},
    )


def main(folder):
    data = load(folder / "dev.npz")
    data = {k: v[data["dates"] < 20220101] for k, v in data.items()}
    st = base_state(data)
    items = []
    for name, params in BENCH.items():
        o, ctl = bands(data, st, **params)
        o = o.loc[data["dates"][o.day.values] >= 20150101].reset_index(drop=True)
        r = simulate(data, o, Config(), ctl)
        score = stats(r)
        for label, cfg in [
            ("stress", replace(Config(), slip=0.02, delay=3)),
            ("large", replace(Config(), position_risk=150.0, daily_risk=450.0)),
        ]:
            score[label] = int(round(simulate(data, o, cfg, ctl).summary["net"]))
        items.append(dict(name=name, **score))
    print(pd.DataFrame(items).to_string(index=False))
    pd.DataFrame(items).to_csv(folder / "benchdev.csv", index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
