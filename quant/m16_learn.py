"""Annual V16 first-contact estimates and portable shallow trees.

Every design sees the same visits, with the identical learner for a given
target. Dollars are positive in the arriving direction for directional scores.
"""

import numpy as np
import pandas as pd

from . import m15_learn
from .m2_sim import COST, USD
from .m16_context import FEATURES as CONTEXT
from .m16_structure import FEATURES as STRUCTURE

ID = ["date", "s", "d"]
GEOMETRY = tuple(m15_learn.TERMS[1:])
DESIGNS = {
    "geometry": GEOMETRY,
    "structure": (*GEOMETRY, *STRUCTURE),
    "full": (*GEOMETRY, *STRUCTURE, *CONTEXT),
}
INPUT = [*m15_learn.INPUT, *STRUCTURE, *CONTEXT]
WIDE = [f"wide_n_{side}_{key}" for side in ("follow", "fade") for key in ("reason", "gross")]
TARGETS = ("early_direction", "wide_common", "wide_direction", "reject")
PARAMS = dict(
    max_iter=32,
    learning_rate=0.05,
    max_depth=2,
    max_leaf_nodes=4,
    min_samples_leaf=200,
    max_bins=63,
    l2_regularization=100.0,
    early_stopping=False,
    random_state=16026,
)


def _aligned(base, extra, fields):
    """All three supplemental tables must cover exactly the V15 open visits."""
    if not extra.columns.is_unique or extra.duplicated(ID).any() or len(extra) != len(base):
        raise ValueError("Duplicate or missing supplemental visit")
    indexer = pd.MultiIndex.from_frame(extra[ID]).get_indexer(pd.MultiIndex.from_frame(base[ID]))
    if (indexer < 0).any():
        raise ValueError("Supplemental visit does not match V15")
    return extra.iloc[indexer][list(fields)].reset_index(drop=True)


def panel(timing, structure, context, paths):
    """Keep outcomes and inputs separate. Never filter a visit by label coverage."""
    base = m15_learn.initial_visits(timing)
    labels = m15_learn.outcomes(base)
    return pd.concat(
        [
            base[m15_learn.INPUT + ["n_split_reason"]],
            labels[["n_gross", "q_result"]],
            _aligned(base, structure, STRUCTURE),
            _aligned(base, context, CONTEXT),
            _aligned(base, paths, WIDE),
        ],
        axis=1,
        verify_integrity=True,
    )


def _design(frame, start, stop):
    days, core, b, _ = m15_learn._design(frame, start, stop)
    extra = frame[[*STRUCTURE, *CONTEXT]].to_numpy(float)
    if not np.isfinite(extra).all() or (abs(extra) > 4).any():
        raise ValueError("Expected bounded available inputs or explicit neutral values")
    return days, np.column_stack((core[:, 1:], extra)), USD * b


def _targets(frame, risk):
    """Train the ordinary path on realized gross, with no cap or stress data."""
    early = frame.n_gross.to_numpy(float)
    reject = frame.q_result
    if (
        not reject.isin(["break", "reject", "expiry", "unknown"]).all()
        or not frame.n_split_reason.isin(["time", "gap", "cancel", "unresolved"]).all()
    ):
        raise ValueError("Unknown first visit or execution state")
    priced = frame.n_split_reason.isin(["time", "gap"]).to_numpy()
    if not np.isfinite(early[priced]).all():
        raise ValueError("Missing priced payoff")
    joint = np.ones(len(frame), bool)
    for side in ("follow", "fade"):
        reason = frame[f"wide_n_{side}_reason"]
        gross = frame[f"wide_n_{side}_gross"]
        if (
            not reason.isin(["target", "stop", "time", "gap", "cancel", "unresolved"]).all()
            or not gross.isna().equals(reason.eq("unresolved"))
            or np.isinf(gross).any()
            or (reason.eq("cancel") & gross.ne(0)).any()
        ):
            raise ValueError("Invalid wide outcome")
        joint &= ~reason.isin(["cancel", "unresolved"]).to_numpy()
    follow, fade = frame[["wide_n_follow_gross", "wide_n_fade_gross"]].to_numpy(float).T
    return dict(
        early_direction=np.where(priced, early / risk, np.nan),
        wide_common=np.where(joint, (follow + fade) / (2 * risk), np.nan),
        wide_direction=np.where(joint, (follow - fade) / (2 * risk), np.nan),
        reject=np.where(reject.eq("unknown"), np.nan, reject.eq("reject").to_numpy(float)),
    )


def decision(d, common, direction):
    """Return a market side after pricing both alternatives and declining ties."""
    d = np.asarray(d)
    c, y = np.asarray(common, float), np.asarray(direction, float)
    if (
        d.shape != c.shape
        or c.shape != y.shape
        or not np.isin(d, [-1, 1]).all()
        or not np.isfinite([c, y]).all()
    ):
        raise ValueError("Invalid common or directional dollar forecast")
    return np.where(c + abs(y) > COST + 1e-12, np.sign(y) * d, 0).astype(int)


def _export(model):
    """Numeric input only. sklearn stores shrinkage inside each terminal value."""
    trees = []
    for (tree,) in model._predictors:
        nodes = []
        for node in tree.nodes:
            if node["is_leaf"]:
                nodes.append([float(node["value"])])
            else:
                if node["is_categorical"]:
                    raise ValueError("Expected numeric split")
                nodes.append(
                    [
                        int(node["feature_idx"]),
                        float(node["num_threshold"]),
                        int(node["left"]),
                        int(node["right"]),
                    ]
                )
        trees.append(nodes)
    return dict(base=float(model._baseline_prediction.item()), trees=trees)


def predict(record, x, *, classifier=False):
    """Score exported trees directly. Input order is stored alongside each fit."""
    x = np.asarray(x, float)
    if x.ndim != 2 or not np.isfinite(x).all():
        raise ValueError("Expected finite predictor matrix")
    score = np.full(len(x), record["base"], dtype=float)
    for tree in record["trees"]:
        pending = [(0, np.arange(len(x)))]
        while pending:
            node_id, rows = pending.pop()
            node = tree[node_id]
            if len(node) == 1:
                score[rows] += node[0]
            else:
                feature, threshold, left, right = node
                take = x[rows, feature] <= threshold
                pending.extend(((left, rows[take]), (right, rows[~take])))
    return np.exp(-np.logaddexp(0, -score)) if classifier else score


def _fit(x, y, days, live, *, classifier):
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

    known = np.isfinite(y)
    if not known.any() or np.isinf(y).any():
        raise ValueError("Missing training observations")
    if classifier:
        if set(y[known]) != {0, 1}:
            raise ValueError("Expected both historical rejection classes")
        model = HistGradientBoostingClassifier(loss="log_loss", **PARAMS)
    else:
        model = HistGradientBoostingRegressor(loss="squared_error", **PARAMS)
    model.fit(x[known], y[known])
    record = _export(model)
    record.update(n=int(known.sum()), first=str(days[known].min()), latest=str(days[known].max()))
    expected = model.predict_proba(live)[:, 1] if classifier else model.predict(live)
    values = predict(record, live, classifier=classifier)
    np.testing.assert_allclose(values, expected, rtol=0, atol=1e-12)
    return values, record


def fit_predict(train, test, *, year):
    """Fit prior completed calendar years. No outcome fields needed for test."""
    import sklearn.ensemble  # noqa: F401 -- load OpenMP before setting the thread limit
    from threadpoolctl import threadpool_limits

    year = int(year)
    cutoff = np.datetime64(f"{year}-01-01")
    days, x, risk = _design(train, np.datetime64("2020-01-01"), cutoff)
    _, live, scale = _design(test, cutoff, np.datetime64(f"{year + 1}-01-01"))
    targets = _targets(train, risk)
    output = test[ID].copy()
    fits = {}
    with threadpool_limits(limits=1):
        for name, terms in DESIGNS.items():
            width = len(terms)
            data = dict(features=list(terms))
            estimate = {}
            for key in TARGETS:
                value, data[key] = _fit(
                    x[:, :width], targets[key], days, live[:, :width], classifier=key == "reject"
                )
                estimate[key] = value if key == "reject" else value * scale
            output[name + "_reject"] = estimate["reject"]
            for arm in ("early", "wide"):
                common = estimate.get(arm + "_common", np.zeros(len(test)))
                direction = estimate[arm + "_direction"]
                prefix = f"{arm}_{name}_"
                output[prefix + "common"] = common
                output[prefix + "direction"] = direction
                output[prefix + "side"] = decision(test.d, common, direction)
            fits[name] = data
    return output, fits


def forecasts(frame):
    """Return one strictly earlier fit per evaluation year and design."""
    if not frame.date.str.startswith("2020-").any() or frame.duplicated(ID).any():
        raise ValueError("Expected a seed year and unique open visits")
    evaluation = frame.loc[frame.date.ge("2021-01-01")]
    fits, forecasts = {}, []
    for year, now in evaluation.groupby(evaluation.date.str[:4]):
        earlier = frame.loc[frame.date.lt(year)]
        scores, fits[year] = fit_predict(earlier, now[INPUT], year=year)
        forecasts.append(scores)
    return pd.concat(forecasts).loc[evaluation.index], fits
