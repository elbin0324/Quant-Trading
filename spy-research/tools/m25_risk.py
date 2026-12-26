"""Thirty-thousand-dollar rolling starts. All policies and sampling intervals are fixed."""

import argparse

from quant.m21_traces import recover
from quant.m24_paths import apply
from tools.m20_verify import same
from tools.m21_audit import load as report
from tools.m21_study import evaluated, read, save
from tools.m23_study import DAYS
from tools.m25_study import HOME, signals


def calculate(version):
    from quant.m25_windows import windows

    old = HOME.parent / f"model{version}"
    e, sc, p = [evaluated(old, k) for k in ("events", "scores", "paths")]
    if version == 24:
        # This archive includes the 2020 fitting inputs as well as later years.
        all_e = read(old, "events")
        tapes = recover(
            all_e, signals(all_e, True), old / "traces.json.gz", read(old, "paths"), horizon=1800
        )
        p = apply(p, evaluated(old, "reviews"), read(old, "actions"))
    elif version == 23:
        tapes = recover(e, sc, old / "traces.json.gz", p, horizon=1800)
    elif version == 25:
        all_e = read(old, "events")
        tapes = recover(
            all_e.assign(d=1),
            signals(all_e, True),
            old / "traces.json.gz",
            read(old, "paths"),
            horizon=1800,
        )
        p = evaluated(old, "timed")
    else:
        raise ValueError("Unexpected study")
    return windows(
        DAYS, e, p, sc, tapes.__getitem__, "full_static" if version == 25 else "full_dynamic"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", type=int, choices=(23, 24, 25))
    cli.add_argument("--build", action="store_true")
    args = cli.parse_args()
    for v in [args.model] if args.model else (23, 24, 25):
        name = f"windows{v}"
        data = calculate(v)
        if args.build:
            save(HOME, name, data)
        else:
            same(report(HOME, name), data, name)
        print(name, [(k, a["6"]["summary"]) for k, a in data["policies"].items()], flush=True)
