"""Multi-output forecast of both sides of three SPY exits. No order interface."""

from dataclasses import dataclass

import numpy as np

VERSION = "spy-conditional-brackets-1"


def decompose(y):
    """Using paired paths isolates the directional component and the common path premium."""
    long, short = y[:, ::2], y[:, 1::2]
    return np.column_stack([0.5 * (long - short), 0.5 * (long + short)])


def combine(z):
    direction = z[:, :3]
    pooled = 0.75 * direction + 0.25 * direction.mean(axis=1, keepdims=True)
    return np.stack([z[:, 3:] + pooled, z[:, 3:] - pooled], axis=2).reshape(len(z), 6)


def _tree(tree):
    return dict(
        left=tree.children_left.tolist(),
        right=tree.children_right.tolist(),
        feature=tree.feature.tolist(),
        cut=tree.threshold.tolist(),
        values=tree.value[:, :, 0].tolist(),
    )


def score_one(model, x):
    if x.ndim != 2 or x.shape[1] != len(model["mean"]) or not np.isfinite(x).all():
        raise ValueError("Invalid predictors")
    z = np.clip((x - model["mean"]) / model["scale"], -5, 5)
    linear = z @ model["weights"] + model["intercept"]
    xt = z.astype(np.float32)
    r = np.arange(len(z))
    votes = np.zeros_like(linear)
    for tree in model["trees"]:
        node = np.zeros(len(x), int)
        left, right, cols, cuts = [np.asarray(tree[k]) for k in ("left", "right", "feature", "cut")]
        for _ in range(7):
            active = left[node] >= 0
            if not active.any():
                break
            go_left = xt[r, cols[node].clip(min=0)] <= cuts[node]
            node = np.where(active, np.where(go_left, left[node], right[node]), node)
        if np.any(left[node] >= 0):
            raise ValueError("Invalid forest depth")
        votes += np.asarray(tree["values"])[node]
    return combine(0.60 * linear + 0.40 * votes / len(model["trees"]))


def fit_one(x, y):
    from sklearn.ensemble import ExtraTreesRegressor
    from sklearn.linear_model import Ridge
    from threadpoolctl import threadpool_limits

    if (
        x.ndim != 2
        or y.shape != (len(x), 6)
        or not len(x)
        or not (np.isfinite(x).all() and np.isfinite(y).all())
    ):
        raise ValueError("Expect six completed payoffs per training example")
    target = decompose(y.clip(-6, 6))
    mu = x.mean(axis=0)
    sd = x.std(axis=0)
    sd[sd < 1e-9] = 1.0
    z = np.clip((x - mu) / sd, -5, 5)
    with threadpool_limits(limits=1):
        ridge = Ridge(alpha=0.04 * len(z), solver="cholesky").fit(z, target)
        forest = ExtraTreesRegressor(
            n_estimators=48,
            max_depth=7,
            min_samples_leaf=256,
            max_features=0.25,
            bootstrap=True,
            max_samples=min(50_000, len(x)),
            random_state=20417,
            n_jobs=3,
        ).fit(z, target)
        model = dict(
            mean=mu.tolist(),
            scale=sd.tolist(),
            weights=ridge.coef_.T.tolist(),
            intercept=ridge.intercept_.tolist(),
            trees=[_tree(t.tree_) for t in forest.estimators_],
        )
        subset = np.linspace(0, len(x) - 1, min(1024, len(x)), dtype=int)
        reference = combine(0.6 * ridge.predict(z[subset]) + 0.4 * forest.predict(z[subset]))
        if not np.allclose(score_one(model, x[subset]), reference, rtol=1e-10, atol=1e-11):
            raise RuntimeError("Export disagrees with original estimator")
    return model


@dataclass
class Calibration:
    numerator: float = 12.5
    denominator: float = 25.0
    count: int = 0

    def update(self, raw, actual):
        """Use each clock's predicted winner only. No realized label enters the choice."""
        k = raw.argmax(axis=1)
        i = np.arange(len(raw))
        selected = actual[i, k]
        ok = np.isfinite(selected)
        estimate = raw[i, k][ok]
        self.count += int(ok.sum())
        self.numerator += float(np.sum(estimate * selected[ok].clip(-6.0, 6.0)))
        self.denominator += float(np.sum(estimate**2))

    @property
    def slope(self):
        return float(np.clip(self.numerator / self.denominator, 0.0, 1.0))


def score(model, chart, gamma):
    """Return raw chart, raw combined, calibrated chart and calibrated combined payoffs in R."""
    if model.get("version") != VERSION or len(chart) != len(gamma):
        raise ValueError("Wrong model or predictor lengths")
    all_missing = np.isnan(gamma).all(axis=1)
    present = np.isfinite(gamma).all(axis=1)
    if not np.all(present | all_missing):
        raise ValueError("Partial options feature set")
    price = score_one(model["chart"], chart)
    both = price.copy()
    if present.any():
        x = np.column_stack([chart[present], gamma[present]])
        both[present] = 0.5 * price[present] + 0.5 * score_one(model["options"], x)
    base = price * model["chart_slope"]
    blended = both * model["combined_slope"]
    blended[all_missing] = base[all_missing]
    return price, both, base, blended


def walk(panel, callback=None):
    """Use strictly earlier labels for both estimators and both calibrations."""
    dates = panel.dates
    if np.any(dates[1:] < dates[:-1]):
        raise ValueError("Decisions must be chronological")
    years = dates.astype("datetime64[Y]").astype(int) + 1970
    y = panel.outcomes
    eligible = np.isfinite(y).all(axis=1)
    has = panel.has_book
    a, b = Calibration(), Calibration()
    out = np.full((len(dates), 4, 6), np.nan)
    summary = []
    for year in range(2017, int(years[-1]) + 1):
        train = (years < year) & eligible
        has_train = train & has
        valid = years == year
        if not (train.any() and has_train.any() and valid.any()):
            raise ValueError(f"Insufficient annual support in {year}")
        model = dict(
            version=VERSION,
            year=year,
            asof=str(dates[train][-1]),
            schema=panel.schema,
            chart_slope=a.slope,
            combined_slope=b.slope,
            chart=fit_one(panel.chart[train], y[train]),
            options=fit_one(
                np.column_stack([panel.chart[has_train], panel.gamma[has_train]]), y[has_train]
            ),
        )
        raw_chart, raw_combined, base, combined = score(
            model, panel.chart[valid], panel.gamma[valid]
        )
        out[valid] = np.stack([raw_chart, raw_combined, base, combined], axis=1)
        summary.append(
            dict(
                year=year,
                asof=model["asof"],
                chart_rows=int(train.sum()),
                gamma_rows=int(has_train.sum()),
                calibration_rows=a.count,
                combined_calibration_rows=b.count,
                chart_slope=a.slope,
                combined_slope=b.slope,
                decisions=int(valid.sum()),
                book_decisions=int((has & valid).sum()),
            )
        )
        # At this point all forecasts of this year have been frozen.
        if callback is not None:
            callback(model)
        a.update(raw_chart, y[valid])
        b.update(raw_combined, y[valid])
    return out, summary
