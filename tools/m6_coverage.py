"""Count real variation and availability at contact, before any plan triggers."""

import json

from quant.m6_panel import read
from quant.m6_train import EV, KEY, inputs


def describe(x):
    if x.empty:
        raise ValueError("No contacts")
    features = x.drop(columns=KEY)
    missing = features.isna().sum()
    if missing.sum():
        raise ValueError("Unexpected missing input in the fit matrix")
    constant = features.columns[features.min() == features.max()].tolist()
    flags = [
        "mem_count",
        "mem_vol_seen",
        "vol_partial_known",
        "has_ma",
        "flow_known",
        "ctx_vix_active",
        "ctx_opt_present",
        "fixed_put_ok",
    ]
    available = {key: int((x["x_" + key] > 0).sum()) for key in flags}
    cash = x.s.between(55800, 79200, inclusive="left")
    return dict(
        contacts=len(x),
        inputs=len(features.columns),
        varying=len(features.columns) - len(constant),
        constant=constant,
        positive_flags=available,
        cash_contacts=int(cash.sum()),
        cash_with_options=int((cash & (x.x_ctx_opt_present > 0)).sum()),
    )


def study():
    out = {}
    for name, years in (("earlier", range(2020, 2025)), ("final", [2025, 2026])):
        x = inputs(read("events", years))
        out[name] = describe(x)
        for year, sample in x.groupby(x.date.str[:4]):
            out[year] = describe(sample)
    # July 2020 produced raw training predictions for calibration only.
    pred = read("pred", range(2021, 2027))
    for name, years in (
        ("development", [2021, 2022, 2023]),
        ("validation", [2024]),
        ("final", [2025, 2026]),
    ):
        frame = pred[pred.date.str[:4].astype(int).isin(years)]
        if frame[EV].isna().any().any():
            raise ValueError("Missing calibrated forecast")
        out.setdefault("best_before_account_limits", {})[name] = {
            plan.removeprefix("ev_"): int(count)
            for plan, count in frame[EV].idxmax(axis=1).value_counts().items()
        }
    return out


if __name__ == "__main__":
    print(json.dumps(study(), indent=2, allow_nan=False))
