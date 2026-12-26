"""Replay five V17 strategies using consistent funding, stops and delays."""

import argparse
from pathlib import Path

from quant.m2_sim import sessions
from quant.m17_account import evaluate, join
from tools.m16_account import read, save


def run(root):
    clock, paths, learn = (read(root, k) for k in ("clock", "paths", "learn"))
    days = [day for day in sessions() if day >= "2021"]
    panel = join(clock.loc[clock.date.ge(days[0])], paths.loc[paths.date.ge(days[0])], learn)
    save(root, *evaluate(panel, days))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    run(cli.parse_args().root)
