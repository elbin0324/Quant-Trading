"""Scalar reconstruction of V16 candidate rows, feature availability and price outcomes."""

from collections import defaultdict
from math import isfinite

from .m6_verify import check, read, session
from .m6c_verify import CALENDAR
from .m15_verify import TERMS, design, labels, stamp
from .m15_verify_archive import equal, records

KEY = ("date", "s", "d")
STRUCTURE = (
    "h_body_1m h_body_5m h_body_15m h_wick_1m h_wick_5m h_wick_15m h_compression "
    "h_overlap h_range_5m h_history_coverage h_history_tests h_history_known h_history_balance "
    "h_history_last h_confluence h_room_ahead h_room_behind h_round_near"
).split()
PEERS = (
    "c_nq_1m c_nq_5m c_nq_pivot c_rty_1m c_rty_5m c_rty_pivot c_vix_easing "
    "c_volume_surge c_volume_pressure c_volume_change"
).split()
FEATURES = {
    "geometry": TERMS[1:],
    "structure": TERMS[1:] + STRUCTURE,
    "full": TERMS[1:] + STRUCTURE + PEERS,
}
CASES = {"normal": ("n", 6, 372), "stress": ("z", 12, 622)}
EARLY = "early_direction"
WIDE = ("wide_common", "wide_direction")
OUTCOMES = (EARLY, *WIDE, "reject")


def key(row):
    return tuple(row[k] for k in KEY)


def matched(folder, name, rows):
    """Require one record for every expected visit and none outside that set."""
    expected = set(rows)
    for r in records(folder, name):
        k = key(r)
        check(k in expected, f"{name} extra or duplicate")
        expected.remove(k)
        yield rows[k], r
    check(not expected, f"{name} missing rows")


def check_structure(r, e):
    check(
        set(e) == set(KEY + tuple(STRUCTURE)) and all(-4 <= e[k] <= 4 for k in STRUCTURE),
        "structure whitelist",
    )
    known = e["h_history_known"]
    near = int(abs(r["level"] - 25 * round(r["level"] / 25)) <= r["band"])
    check(
        known in range(5)
        and e["h_history_tests"] in range(5)
        and known <= e["h_history_tests"]
        and abs(e["h_history_balance"]) <= 1
        and (known or e["h_history_balance"] == 0)
        and e["h_history_last"] in (-1, 0, 1)
        and (known == 0) == (e["h_history_last"] == 0)
        and 0 < e["h_history_coverage"] <= 1
        and e["h_confluence"] in range(4)
        and e["h_round_near"] == near <= e["h_confluence"]
        and 0 < min(e["h_room_ahead"], e["h_room_behind"])
        and 0 <= e["h_overlap"] <= 1
        and e["h_range_5m"] >= 0
        and all(abs(e[k]) <= 1 for k in STRUCTURE[3:6]),
        "structure bounds or prior tests",
    )


def check_context(r, a):
    t, pivot, peer = r["s"], r["pivot_s"], a["peer_s"]
    check(
        a["pivot_s"] == pivot
        and a["volume_m"] == (t - 2) // 60 - 1
        and a["pivot_m"] == (pivot - 2) // 60 - 1
        and t - 16 <= peer <= t - 6
        and t - 76 <= a["start_1m"] <= t - 66
        and t - 316 <= a["start_5m"] <= t - 306
        and all(a[k + "_age"] in range(-1, 181) for k in ("nq", "rty", "vix")),
        "information clock",
    )
    for field in PEERS:
        ok = a[field + "_ok"]
        check(
            ok in (0, 1) and -4 <= r[field] <= 4 and (ok or r[field] == 0),
            "unavailable measurement",
        )
        if not ok:
            continue
        _, market, lag = field.split("_")
        if market == "volume":
            continue
        if market == "vix":
            check(
                r["date"] >= "2023-07-24" and 55800 <= a["start_5m"] and t < 79200, "cash VIX only"
            )
            lag = "5m"
        first = pivot if lag == "pivot" else a["start_" + lag]
        expected = {"1m": t - 66, "5m": t - 306, "pivot": pivot}[lag]
        age = a[market + "_age"]
        check(
            0 <= first < peer
            and 0 <= expected - first <= 10
            and 0 <= t - 6 - peer <= 10
            and age >= 0
            and age + t - 6 - peer < (90 if market == "vix" else 30),
            "peer freshness",
        )
    check(
        a["c_volume_change_ok"] <= a["c_volume_surge_ok"] == a["c_volume_pressure_ok"]
        and abs(r["c_volume_pressure"]) <= 1.0000000001
        and (r["date"] <= "2026-07-31" or not a["c_volume_surge_ok"]),
        "volume availability",
    )


def extended(r, path, prices):
    """Check clocks, actual signed cash, and the bridge against V15 where clocks coincide."""
    date, s, d = key(r)
    deadline = s + 1800
    for mode in ("bridge", "wide"):
        for p, delay, _ in CASES.values():
            start, entry = r[p + "_entry_s"], r[p + "_entry"]
            for label, sign in (("follow", d), ("fade", -d)):
                pref = f"{mode}_{p}_{label}_"
                end, price, reason, gross, hit, mark, low, high = (
                    path[pref + k]
                    for k in ("exit_s", "exit", "reason", "gross", "trigger", "mark", "low", "high")
                )
                check(
                    reason in ("time", "stop", "target", "cancel", "gap", "unresolved")
                    and s < end <= session(date)
                    and (reason == "cancel") == (start is None) == (entry is None)
                    and (price is None) == (reason in ("cancel", "unresolved"))
                    and (hit is None) == (mark is None),
                    "settlement status",
                )
                stamp(prices, date, end, price)
                stamp(prices, date, hit, mark)
                goal = r["b"] if mode == "bridge" else r["excursion"]
                due, kind = deadline, "time"
                if hit is not None:
                    x = sign * (mark - r["level"])
                    check(s < hit <= deadline and (x >= goal or x <= -r["b"]), "crossing geometry")
                    if hit + delay < deadline:
                        due, kind = hit + delay, "target" if x > 0 else "stop"
                if reason in ("time", "stop", "target"):
                    check(reason == kind and due <= end < due + 10, "execution deadline")
                if reason == "unresolved":
                    check(gross is None, "missing settlement")
                elif reason == "cancel":
                    check(gross == 0, "canceled order")
                else:
                    check(
                        start <= end
                        and gross == sign * 5 * (price - entry)
                        and low <= min(price, entry) <= max(price, entry) <= high,
                        "marked payoff",
                    )
                if mode == "bridge":
                    first = r["trigger"]
                    if (
                        first is not None
                        and first <= deadline
                        and reason not in ("gap", "cancel", "unresolved")
                    ):
                        check(first == hit and r["mark"] == mark, "bridge crossing")
                    early = r[p + "_split_reason"]
                    if early in ("cancel", "gap", "unresolved") or (
                        first is not None and first + delay <= s + 600
                    ):
                        check(
                            end == r[p + "_split_s"] and price == r[p + "_split"],
                            "early and bridge exit",
                        )
    r.update(path)


def targets(r):
    scale = 5 * r["b"]
    early = r["n_gross"] / scale if r["n_split_reason"] in ("time", "gap") else None
    follow, fade = r["wide_n_follow_gross"], r["wide_n_fade_gross"]
    common = direction = None
    if r["n_entry"] is not None and follow is not None and fade is not None:
        common = (follow + fade) / (2 * scale)
        direction = (follow - fade) / (2 * scale)
    reject = None if r["q_result"] == "unknown" else int(r["q_result"] == "reject")
    return {EARLY: early, WIDE[0]: common, WIDE[1]: direction, "reject": reject}


def inputs(folder, prior):
    check(read(prior / "accounts.json")["days"] == CALENDAR, "prior sessions")
    rows, prices = {}, defaultdict(dict)
    for r in records(prior, "timing"):
        if r["stage"] != 1:
            continue
        b, p0, vector = design(r)
        if not 0 < p0 < 1:
            continue
        k = key(r)
        day, s, _ = k
        check(k not in rows and s == r["visit_s"] and s <= session(day) - 1845, "first visits")
        for clock, price in (
            ("s", "visit"),
            ("trigger", "mark"),
            ("pivot_s", "level"),
            ("n_entry_s", "n_entry"),
            ("z_entry_s", "z_entry"),
            ("n_split_s", "n_split"),
            ("z_split_s", "z_split"),
        ):
            stamp(prices, day, r[clock], r[price])
        r.update(
            b=b, **dict(zip(FEATURES["geometry"], vector[1:], strict=True)), **labels(r, b, p0)
        )
        rows[k] = r
    evaluation = {k: r for k, r in rows.items() if k[0] >= "2021"}
    for r, v in matched(prior, "learn", evaluation):
        equal(
            v,
            "prior labels",
            b=r["b"],
            q_result=r["q_result"],
            n_gross=r["n_gross"],
            z_gross=r["z_gross"],
        )
        r["direct_gross"] = v["direct_gross"]
        r["v15_gross"], r["v15_side"] = v["hit_gross"], v["hit_side"]
        check(
            r["v15_side"] in (0, r["d"])
            and bool(r["v15_side"]) == (abs(r["v15_gross"]) > 3.72 + 1e-12),
            "prior approval",
        )
    for r, h in matched(folder, "structure", rows):
        check_structure(r, h)
        r.update(h)
    for r, c in matched(folder, "context", rows):
        check(set(c) == set((*KEY, *PEERS)), "context whitelist")
        r.update(c)
    for r, a in matched(folder, "context-audit", rows):
        check_context(r, a)
        r["available"] = {k for k in PEERS if a[k + "_ok"]}
    for r, path in matched(folder, "paths", rows):
        extended(r, path, prices)
        r["targets"] = targets(r)
        r["x"] = tuple(r[k] for k in FEATURES["full"])
        check(all(isfinite(v) for v in r["x"]), "finite model inputs")
    return rows, evaluation


def verify_tree(tree, width):
    """Return reachable leaves. All internal nodes must be numerical, within the feature set."""
    pending = [(0, 0)]
    leaves = set()
    seen = set()
    while pending:
        j, depth = pending.pop()
        check(
            type(j) is int and 0 <= j < len(tree) and j not in seen and depth <= 2, "malformed tree"
        )
        seen.add(j)
        node = tree[j]
        check(len(node) in (1, 4) and all(isfinite(v) for v in node), "invalid node")
        if len(node) == 1:
            leaves.add(j)
        else:
            feature, _, left, right = node
            check(type(feature) is int and 0 <= feature < width, "inadmissible feature index")
            pending.extend([(left, depth + 1), (right, depth + 1)])
    check(len(seen) == len(tree) and 1 <= len(leaves) <= 4, "tree depth or leaves")
    return leaves


def fit_score(fit, width, sample, test, classifier):
    """Reconstruct the leaf gradients conditional on each published split.

    Use only prior eligible observations to check regularized leaf updates.
    Predict all current visits in the same traversal but never use their labels.
    """
    from math import exp, log
    from statistics import fmean

    y = [v for _, _, v in sample]
    n = len(y)
    average = fmean(y)
    base = log(average / (1 - average)) if classifier else average
    equal(fit, "fit sample", n=n, first=min(v[0] for v in sample), latest=max(v[0] for v in sample))
    check(abs(fit["base"] - base) < 1e-11 and len(fit["trees"]) == 32, "tree count or prior mean")
    x = [v for _, v, _ in sample] + test
    prediction = [fit["base"]] * len(x)
    largest = 0
    for tree in fit["trees"]:
        leaves = verify_tree(tree, width)
        grad = [0.0] * len(tree)
        hess = [0.0] * len(tree)
        count = [0] * len(tree)
        for i, features in enumerate(x):
            j = 0
            while len(node := tree[j]) > 1:
                col, threshold, left, right = node
                j = left if features[col] <= threshold else right
            old = prediction[i]
            prediction[i] += node[0]
            if i >= n:
                continue
            count[j] += 1
            if classifier:
                p = 1 / (1 + exp(-old))
                grad[j] += y[i] - p
                hess[j] += p * (1 - p)
            else:
                grad[j] += y[i] - old
        for j in leaves:
            check(count[j] >= 200, "small historical leaf")
            increment = 0.05 * grad[j] / (100 + (hess[j] if classifier else count[j]))
            residual = abs(increment - tree[j][0])
            largest = max(largest, residual)
            # Histogram fitting converts individual gradients to float32.
            check(
                residual < 1e-7,
                f"prior leaf update {residual:.3g} in round {fit['trees'].index(tree) + 1}",
            )
    output = prediction[n:]
    return [1 / (1 + exp(-v)) for v in output] if classifier else output, largest


def trade(common, direction, d):
    if not direction or common + abs(direction) <= 3.72 + 1e-12:
        return 0
    return d if direction > 0 else -d


def models(folder, rows, evaluation):
    fits = read(folder / "fits.json")
    years = sorted({day[:4] for day in CALENDAR})
    check(set(fits) == set(years), "scored years")
    columns = set(KEY)
    for design_name in FEATURES:
        columns.add(design_name + "_reject")
        for path in ("early", "wide"):
            for field in ("common", "direction", "side"):
                columns.add(f"{path}_{design_name}_{field}")
    for r, a in matched(folder, "learn", evaluation):
        check(set(a) == columns, "forecast schema")
        r.update(a)
    largest = 0
    for year in years:
        earlier = [r for r in rows.values() if r["date"] < year]
        test = [r for r in evaluation.values() if r["date"].startswith(year)]
        x = [r["x"] for r in test]
        check(fits[year].keys() == FEATURES.keys(), "annual designs")
        for name, fields in FEATURES.items():
            spec = fits[year][name]
            check(spec["features"] == fields, "published feature order")
            estimates = {}
            for target in OUTCOMES:
                sample = [
                    (r["date"], r["x"], r["targets"][target])
                    for r in earlier
                    if r["targets"][target] is not None
                ]
                estimates[target], error = fit_score(
                    spec[target], len(fields), sample, x, target == "reject"
                )
                largest = max(largest, error)
            for i, r in enumerate(test):
                check(
                    abs(r[name + "_reject"] - estimates["reject"][i]) < 1e-12, "rejection forecast"
                )
                scale = 5 * r["b"]
                for path in ("early", "wide"):
                    c = 0 if path == "early" else scale * estimates["wide_common"][i]
                    direction = scale * estimates[path + "_direction"][i]
                    p = path + "_" + name + "_"
                    check(
                        abs(r[p + "common"] - c) < 1e-10
                        and abs(r[p + "direction"] - direction) < 1e-10
                        and r[p + "side"] == trade(c, direction, r["d"]),
                        "economic forecast",
                    )
    return largest
