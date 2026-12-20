"""Compare independent one/three-second visits, then replay identical three-second origins."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m5_panel import dump
from quant.m12_execution import DELAYS, FEES
from quant.m15_learn import ID

ROOT = Path("artifacts/model15")
HITS = ("break", "reject")
PRICED = ("time", "gap")


def match(one, three):
    """Allow up to two seconds on the same pivot. Reject ambiguous matches on either side."""
    keys = ["date", "d", "level"]
    candidates = (
        one[keys + ["pivot_s"]]
        .assign(i=np.arange(len(one)))
        .merge(three[keys + ["pivot_s"]].assign(j=np.arange(len(three))), on=keys)
    )
    nearby = candidates.loc[(candidates.pivot_s_x - candidates.pivot_s_y).abs().le(2)]
    unique = ~(nearby.i.duplicated(False) | nearby.j.duplicated(False))
    pairs = nearby.loc[unique]
    details = dict(
        no_one_counterpart=len(three) - nearby.j.nunique(),
        no_three_counterpart=len(one) - nearby.i.nunique(),
        ambiguous_one=nearby.i.nunique() - len(pairs),
        ambiguous_three=nearby.j.nunique() - len(pairs),
    )
    return pairs.i.to_numpy(), pairs.j.to_numpy(), details


def amount(series):
    return float(round(series.sum(), 2))


def median(series):
    return float(series.median()) if len(series) else None


def inspect(a):
    """A fixed incoming-direction comparison. It pays both legs independently of forecasts."""
    if (
        a.duplicated(ID).any()
        or not a.stage.eq(1).all()
        or not a.d.isin([-1, 1]).all()
        or not a.q_result.isin([*HITS, "expiry", "unknown"]).all()
        or not a.q_result.isin(HITS).equals(a.trigger.le(a.visit_s + 600))
        or not a.visit_s.eq(a.s).all()
        or not (a.visit - a.level).abs().lt(a.b).all()
    ):
        raise ValueError("Invalid first visit or crossing")
    out = dict(rows=len(a), days=a.date.nunique(), labels=a.q_result.value_counts().to_dict())
    for prefix, delay in DELAYS.items():
        reason = a[prefix + "_split_reason"]
        entry, split = a[prefix + "_entry"], a[prefix + "_split"]
        priced = reason.isin(PRICED)
        gross = (USD * a.d * (split - entry)).where(~reason.eq("cancel"), 0.0)
        if (
            not reason.isin([*PRICED, "cancel", "unresolved"]).all()
            or not reason.eq("cancel").equals(entry.isna())
            or not priced.equals(split.notna())
            or not np.allclose(a[prefix + "_gross"], gross, equal_nan=True, rtol=0, atol=1e-8)
        ):
            raise ValueError("Inconsistent path or gross amounts")
        net = gross - FEES[delay] * priced
        out[prefix] = dict(
            status=reason.value_counts().to_dict(),
            by_entry=int(a.trigger.le(a[prefix + "_entry_s"]).sum()),
            known=int(net.notna().sum()),
            gross=amount(gross),
            net=amount(net),
            mean_net=float(net.mean()) if net.notna().any() else None,
        )
    mes = a[["mes_entry", "mes_split"]]
    if (
        np.isinf(mes).any().any()
        or mes.mod(0.25).gt(0).any().any()
        or mes.le(0).any().any()
        or (a.mes_entry.notna() & a.n_entry.isna()).any()
        or (a.mes_split.notna() & a.n_split.isna()).any()
    ):
        raise ValueError("Invalid MES marks")
    settled = a.n_split_reason.isin(PRICED)
    both = settled & mes.notna().all(axis=1)
    out["ordinary_mes"] = dict(
        paired=int(both.sum()),
        unpaired=int((settled & ~both).sum()),
        paired_es_gross=amount(a.n_gross[both]),
        paired_mes_gross=amount(micro(a)[both]),
        unpaired_es_gross=amount(a.n_gross[settled & ~both]),
    )
    for model in ("direct", "hit"):
        side = a[model + "_side"]
        active = side.ne(0)
        known = both & active
        signed = side * a.d
        out["ordinary_mes"][model] = dict(
            approvals=int(active.sum()),
            paired=int(known.sum()),
            es_net=amount((signed * a.n_gross - FEES[6])[known]),
            mes_net=amount((signed * micro(a) - FEES[6])[known]),
        )
    return out


def micro(a):
    return USD * a.d * (a.mes_split - a.mes_entry)


def compare(a, b):
    """First argument uses one-second data. Changes are first minus three-second."""
    a, b = a.reset_index(drop=True), b.reset_index(drop=True)
    hits = a.q_result.isin(HITS) & b.q_result.isin(HITS)
    lead = (b.trigger - a.trigger)[hits]
    change = (a.visit_s - b.visit_s).abs()
    out = dict(
        rows=len(a),
        same_visit=int(change.eq(0).sum()),
        same_excursion=int(a.excursion.eq(b.excursion).sum()),
        same_width=int(a.b.eq(b.b).sum()),
        median_abs_visit_change=median(change),
        both_hit=int(hits.sum()),
        earlier=int(lead.gt(0).sum()),
        later=int(lead.lt(0).sum()),
        same_clock=int(lead.eq(0).sum()),
        earlier_over_2s=int(lead.gt(2).sum()),
        opposite=int(a.q_result[hits].ne(b.q_result[hits]).sum()),
        median_lead_on_earlier=median(lead[lead > 0]),
        transitions=pd.crosstab(a.q_result, b.q_result).T.to_dict(),
        both_hit_approved=int((a.hit_side.ne(0) & b.hit_side.ne(0)).sum()),
        hit_gate_changes=int(a.hit_side.ne(b.hit_side).sum()),
        direct_gate_changes=int(a.direct_side.ne(b.direct_side).sum()),
        changed_hit_forecast=int(a.p_hit.ne(b.p_hit).sum()),
    )
    for prefix, delay in DELAYS.items():
        priced = a[prefix + "_split_reason"].isin(PRICED) & b[prefix + "_split_reason"].isin(PRICED)
        entry = USD * a.d * (b[prefix + "_entry"] - a[prefix + "_entry"])
        exit_ = USD * a.d * (a[prefix + "_split"] - b[prefix + "_split"])
        gross_a, gross_b = a[prefix + "_gross"], b[prefix + "_gross"]
        delta = (gross_a - gross_b)[priced]
        same = a[prefix + "_split_s"].eq(b[prefix + "_split_s"])
        out[prefix] = dict(
            paired=int(priced.sum()),
            different_exit_s=int((priced & ~same).sum()),
            changed_gross=int(delta.ne(0).sum()),
            one_gross=amount(gross_a[priced]),
            three_gross=amount(gross_b[priced]),
            one_net=amount(gross_a[priced] - FEES[delay]),
            three_net=amount(gross_b[priced] - FEES[delay]),
            entry_change=amount(entry[priced]),
            exit_change=amount(exit_[priced]),
            net_change=amount(delta),
            mean_absolute_change=float(abs(delta).mean()) if len(delta) else None,
        )
    es = a.n_split_reason.isin(PRICED) & b.n_split_reason.isin(PRICED)
    paired = es & micro(a).notna() & micro(b).notna()
    out["ordinary_mes"] = dict(
        paired=int(paired.sum()),
        unpaired=int((es & ~paired).sum()),
        one_es_gross=amount(a.n_gross[paired]),
        three_es_gross=amount(b.n_gross[paired]),
        one_mes_gross=amount(micro(a)[paired]),
        three_mes_gross=amount(micro(b)[paired]),
        one_mes_net=amount(micro(a)[paired] - FEES[6]),
        three_mes_net=amount(micro(b)[paired] - FEES[6]),
        mes_change=amount((micro(a) - micro(b))[paired]),
        es_change=amount((a.n_gross - b.n_gross)[paired]),
    )
    return out


def study(rows):
    if set(rows.arm) != {"one", "three", "locked"}:
        raise ValueError("Expected one, three and locked arms")
    arms = {name: a.sort_values(ID, ignore_index=True) for name, a in rows.groupby("arm")}
    one, three, locked = arms["one"], arms["three"], arms["locked"]
    frozen = [
        *ID,
        "pivot_s",
        "level",
        "visit",
        "excursion",
        "b",
        "p0",
        "p_hit",
        "direct_gross",
        "hit_gross",
        "direct_side",
        "hit_side",
    ]
    if not three[frozen].equals(locked[frozen]) or (three.s % 3).any():
        raise ValueError("Fixed origins or forecasts changed")
    result = {name: inspect(a) for name, a in arms.items()}
    i, j, details = match(one, three)
    result["origin_match"] = dict(**details, **compare(one.iloc[i], three.iloc[j]))
    result["fixed_visit"] = compare(locked, three)
    return result


def write(root=ROOT):
    rows = pd.read_csv(root / "cadence.csv.gz", float_precision="round_trip")
    result = study(rows)
    dump(root / "cadence-compare.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    print(json.dumps(write(parser.parse_args().root), indent=2))
