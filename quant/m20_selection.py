"""Paired whole-month resampling of the already published, overlapping V16/17 books."""

import csv
import gzip
import json
from decimal import Decimal
from pathlib import Path

import numpy as np

DRAWS = 20_000
SEED = 19019
CASES = ("normal", "stress")


def cents(amount):
    exact = Decimal(str(amount)) * 100
    if int(exact) != exact:
        raise ValueError("Fractional cent in settlement")
    return int(exact)


def bands(month_cents, sizes, *, seed=SEED, draws=DRAWS):
    """Maximum centered error across models and costs, standardized by original SEs."""
    x = np.array(month_cents, dtype=float) / 100
    n = np.asarray(sizes, dtype=float)
    m = len(n)
    if (
        m < 2
        or x.ndim != 2
        or n.shape != (m,)
        or x.shape[0] != m
        or np.any(n <= 0)
        or not np.isfinite(n).all()
        or not np.isfinite(x).all()
    ):
        raise ValueError("Need aligned monthly sums and positive calendar counts")
    avg = x.sum(axis=0) / n.sum()
    error = x - n[:, None] * avg
    se = np.sqrt(m / (m - 1) * np.square(error).sum(axis=0)) / n.sum()
    varying = se > 1e-12
    if not varying.any():
        return avg, se, 0.0
    # The same months are sampled for every model and both execution assumptions.
    rng = np.random.default_rng(seed)
    weights = np.zeros((draws, m), dtype=np.int32)
    np.add.at(weights, (np.arange(draws)[:, None], rng.integers(0, m, size=(draws, m))), 1)
    centered = (weights @ error[:, varying]) / (weights @ n)[:, None]
    maximum = (centered / se[varying]).max(axis=1)
    return avg, se, float(np.quantile(maximum, 0.95))


def read_accounts(home):
    days, books, version, rows = [], {}, {}, []
    for number in (16, 17):
        base = home / f"model{number}"
        data = json.loads((base / "accounts.json").read_text())
        if days and data["days"] != days:
            raise ValueError("Calendars differ")
        days = data["days"]
        for name, book in data["accounts"].items():
            if (
                name in books
                or set(book) != set(CASES)
                or any(b["unresolved"] for b in book.values())
            ):
                raise ValueError("Duplicate, incomplete or unresolved portfolio")
            books[name], version[name] = book, number
        with gzip.open(base / "portfolio.csv.gz", "rt", newline="") as f:
            for row in csv.DictReader(f):
                if row["policy"] not in data["accounts"]:
                    raise ValueError("Orphan policy")
                if row["scenario"] not in CASES or row["date"] not in days:
                    raise ValueError("Unknown scenario or session")
                filled = row["status"] == "sent" and row["reason"] != "cancel"
                if filled != bool(row["net"]):
                    raise ValueError("Order state and settlement disagree")
                if row["net"]:
                    rows.append((row["date"], (row["policy"], row["scenario"]), cents(row["net"])))
    if len(days) != 1482 or days != sorted(set(days)) or len(books) != 15:
        raise ValueError("Unexpected study dimensions")
    return days, books, version, rows


def analyze(home=Path("artifacts")):
    days, books, version, rows = read_accounts(home)
    cols = [(name, case) for name in books for case in CASES]
    counts = np.zeros((len(days), len(cols)), dtype=np.int64)
    cash = np.zeros_like(counts)
    dates = {d: i for i, d in enumerate(days)}
    for day, key, net in rows:
        i, j = dates[day], cols.index(key)
        counts[i, j] += 1
        cash[i, j] += net
    months, idx = np.unique([d[:7] for d in days], return_inverse=True)
    monthly = np.zeros((len(months), len(cols)), dtype=np.int64)
    np.add.at(monthly, idx, cash)
    if len(months) != 72:
        raise ValueError("Unexpected calendar span")
    avg, se, multiplier = bands(monthly, np.bincount(idx))
    annual = {
        y: monthly[np.char.startswith(months, y)].sum(axis=0) for y in sorted({d[:4] for d in days})
    }
    reports = {}
    for j, (name, case) in enumerate(cols):
        book = books[name][case]
        net = int(cash[:, j].sum())
        n = int(counts[:, j].sum())
        in_range = int(((counts[:, j] >= 1) & (counts[:, j] <= 3)).sum())
        if net != cents(book["net"]) or n != book["n"] or in_range != book["activity"]["in_band"]:
            raise ArithmeticError("Settlements do not match the published book")
        if sum(int(v[j]) for y, v in annual.items() if y >= "2025") != cents(book["recent"]["net"]):
            raise ArithmeticError("Recent subtotal mismatch")
        yearly = {y: int(total[j]) / 100 for y, total in annual.items()}
        best = max(yearly, key=yearly.get)
        reports.setdefault(name, {})[case] = dict(
            version=version[name],
            n=n,
            active=int(np.count_nonzero(counts[:, j])),
            active_months=int(len(set(months[idx[counts[:, j] > 0]]))),
            one_to_three=in_range,
            net=net / 100,
            annual=yearly,
            recent=book["recent"]["net"],
            best_year=best if n else None,
            without_best_year=(net - int(annual[best][j])) / 100,
            daily=float(avg[j]),
            cluster_se=float(se[j]),
            simultaneous_lower=float(avg[j] - multiplier * se[j]),
        )
    best = max(reports, key=lambda name: min(reports[name][c]["net"] for c in CASES))
    return dict(
        interpretation="Exploratory USD per scheduled session. Familiar dates and models. "
        "Uncertainty excludes earlier strategy selection and dependence between months.",
        start=days[0],
        end=days[-1],
        dates=len(days),
        months=len(months),
        draws=DRAWS,
        seed=SEED,
        simultaneous_multiplier=multiplier,
        series=len(cols),
        varying=int(np.sum(se > 1e-12)),
        cash_benchmark=0,
        highest_minimum=best,
        policies=reports,
    )


if __name__ == "__main__":
    result = analyze()
    folder = Path("artifacts/model20")
    folder.mkdir(exist_ok=True)
    (folder / "selection.json").write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
    print(result["highest_minimum"], result["policies"][result["highest_minimum"]])
