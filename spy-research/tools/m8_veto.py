"""Are the forecast overrides or contrarian trades responsible for the loss?"""

import numpy as np

from quant.m4_account import fills
from quant.m5_panel import dump
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m7_account import IDENTITY
from quant.m8_account import assemble, describe, paired, route
from quant.m8_learn import PRIMARY
from tools.m8_panel import load
from tools.m8_study import check, data
from tools.m8_train import OUT


def vetoes(t, p):
    side = np.sign(p[PRIMARY])
    conflict = side * p.cue < 0
    opposing = (
        (side * t.m_es300 < 0)
        & (side * t.m_es1800 < 0)
        & (side * t.m_nq1800 < 0)
        & (side * t.m_rty1800 < 0)
    )
    opposing &= t[["m_valid300", "m_valid1800", "m_nqok1800", "m_rtyok1800"]].eq(1).all(axis=1)
    return dict(base=conflict & False, agreement=conflict, trend=opposing, both=opposing | conflict)


def study():
    check()
    study = get(OUT / "summary.json")
    result = {}
    for stage, years in STAGES.items():
        dates = [r["date"] for r in study["days"] if int(r["date"][:4]) in years]
        panel, pred = load(years), data(years, "pred")
        a = assemble(panel, pred)
        base = {}
        result[stage] = {}
        for rule, block in vetoes(panel, pred).items():
            period = result[stage][rule] = {}
            for stress in ("normal", "both"):
                rows = route(a[~block], PRIMARY, stress)
                stats = describe(rows, dates)
                if rule == "base":
                    if stats != study["periods"][stage][PRIMARY][stress]:
                        raise ValueError("Baseline does not reconcile")
                    base[stress] = rows
                original = fills(base[stress])
                dropped = original.merge(a[block][IDENTITY], on=IDENTITY, validate="one_to_one")
                diff = paired(rows, base[stress], dates)
                period[stress] = dict(
                    **stats,
                    vs_base=diff,
                    vetoed=len(dropped),
                    withheld_wins=round(dropped.net.clip(lower=0).sum(), 2),
                    avoided_losses=round(-dropped.net.clip(upper=0).sum(), 2),
                    blocked_net=round(dropped.net.sum(), 2),
                    routing=round(diff["change"] + dropped.net.sum(), 2),
                )
            m = period["normal"]
            print(
                stage,
                rule,
                m["n"],
                round(m["coverage"], 3),
                m["net"],
                period["both"]["net"],
                m["unresolved"],
            )
    return result


if __name__ == "__main__":
    dump(OUT / "veto.json", study())
