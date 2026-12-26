"""Describe realized losses by time and projected net. Recheck the final window in full accounts."""

from quant.m5_panel import dump
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_study import get
from quant.m7_account import IDENTITY
from quant.m8_account import assemble, describe, paired, route
from quant.m8_learn import PRIMARY
from tools.m8_panel import load
from tools.m8_study import check, data
from tools.m8_train import OUT


def stats(b):
    return dict(
        n=len(b),
        long=int((b.side > 0).sum()),
        expected=round(float((b.forecast * b.side - b.cost).sum()), 2),
        gross=round(float(b.gross.sum()), 2),
        net=round(float(b.net.sum()), 2),
        losses=int((b.net < 0).sum()),
    )


def partitions(b):
    blocks = dict(
        overnight=b.window == 0,
        morning=b.window == 1,
        afternoon=b.window == 2,
        at_most_one=b.score <= 1,
        one_to_three=(b.score > 1) & (b.score <= 3),
        over_three=b.score > 3,
        aligned=b.quality == "aligned",
        unverified=b.quality == "unverified",
    )
    return {k: stats(b[v]) for k, v in blocks.items()}


def study():
    check()
    report = get(OUT / "summary.json")
    out = {}
    for name, years in STAGES.items():
        dates = [d["date"] for d in report["days"] if int(d["date"][:4]) in years]
        a = assemble(load(years), data(years, "pred"))
        out[name] = {}
        if not ((a.trigger >= 66600) == (a.window == 2)).all():
            raise ValueError("Unexpected window definition")
        for s in SCENARIOS:
            orig = route(a, PRIMARY, s)
            if describe(orig, dates) != report["periods"][name][PRIMARY][s]:
                raise ValueError("Published account mismatch")
            less = route(a[a.window != 2], PRIMARY, s)
            keys = IDENTITY + ["side", "entry_s", "exit_s", "net"]
            if not orig.loc[orig.window != 2, keys].reset_index(drop=True).equals(less[keys]):
                raise ValueError("Earlier windows changed")
            out[name][s] = dict(
                original=partitions(orig),
                annual={k: partitions(b) for k, b in orig.groupby(orig.date.str[:4])},
                no_afternoon=describe(less, dates),
                change=paired(less, orig, dates),
            )
            result = out[name][s]["no_afternoon"]
            print(
                name,
                s,
                result["n"],
                result["net"],
                round(result["frequency"], 3),
                round(result["coverage"], 3),
                result["net_without_best_two"],
                out[name][s]["change"],
            )
    return out


if __name__ == "__main__":
    dump(OUT / "clock.json", study())
