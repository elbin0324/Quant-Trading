"""Extract simultaneous ES activity and a lagged, basis-adjusted SPY options map."""

from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from . import m2_tape


def extract(archive, tape, out):
    out.mkdir(exist_ok=False, parents=True)
    counts = Counter()
    with ZipFile(archive) as z:
        names = [n for n in z.namelist() if m2_tape.WEEK.fullmatch(n) or n == m2_tape.ODD_WEEK]
        names.sort(key=lambda n: n.replace("013csv.csv", "13.csv"))
        for day, block in m2_tape._sessions(z, names, counts, add_context=True):
            dst = f"{day}.npy"
            original = np.load(tape / dst, allow_pickle=False)
            if not np.array_equal(original, block[:, :5], equal_nan=True):
                raise ValueError(f"Context is not aligned to ES for {day}")
            np.save(out / dst, block[:, 5:], allow_pickle=False)
            counts["verified"] += len(block)
            counts["volume"] += int(np.isfinite(block[:, 5]).sum())
            counts["spy"] += int(np.isfinite(block[:, 6]).sum())
    return counts


def project(surface, a, spots):
    """Completed five-minute clock, no same-day options. Hold map to next update."""
    out = np.full((78, 9), np.nan)
    marks = []
    for i in range(1, 78):
        t = 55800 + 300 * i
        z = a[:, 0].searchsorted(t)
        b = a[:, 0].searchsorted(t - 60)
        p = spots[b:z]
        es = a[b:z, 1]
        if len(p) < 12 or not np.isfinite(p).all() or np.ptp(p) < 0.01 or np.ptp(es) < 0.25:
            continue
        if t - a[z - 1, 0] > 6 or np.diff(a[b:z, 0]).max() > 8:
            continue
        basis = es - 10 * p
        base = float(np.median(basis))
        if (
            abs(base) > es[-1] * 0.03
            or np.median(np.abs(basis - base)) > 1.5
            or abs(basis[-1] - base) > 3
        ):
            continue
        marks.append((i, p[-1], base))
    if not marks:
        return out
    idx, spot, basis = np.asarray(marks).T
    tab = surface.reprice(idx * 5, spot)
    call, put = tab["calls"], tab["puts"]
    gross = (call + put).sum(axis=1)

    def to_es(strike):
        return np.rint(4 * (strike * 10 + basis)) / 4

    out[idx.astype(int)] = np.column_stack(
        (
            to_es(tab["call_wall"]),
            to_es(tab["put_wall"]),
            call.max(1) / call.sum(1),
            put.max(1) / put.sum(1),
            tab["zero"] / gross,
            (call - put).sum(1) / gross,
            np.log(gross),
            tab["call_wall"],
            tab["put_wall"],
        )
    )
    return out


def surfaces(data, out):
    from .sp_gamma import Surface
    from .sp_setup import C
    from .v1_panel import lagged, load

    days, paths = load(data)
    out.mkdir(exist_ok=False, parents=True)
    previous = None
    counts = Counter()
    for day, book, older in lagged(days, paths):
        f = data / "m3aux" / f"{day}.npy"
        if f.exists() and previous is not None and len(previous) == 390:
            surf = Surface.prepare(day, previous[-1, C], book, older)
            if surf is not None:
                aux = np.load(f, allow_pickle=False)
                a = np.load(data / "m2" / f"{day}.npy", allow_pickle=False)
                mapped = project(surf, a, aux[:, 1])
                n = int(np.isfinite(mapped[:, 0]).sum())
                if n:
                    np.save(out / f"{day}.npy", mapped, allow_pickle=False)
                    counts["maps"] += n
                    counts[day[:4]] += 1
        previous = days[day]
    return counts


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--data", type=Path, default=Path("data"))
    args = p.parse_args()
    print(extract(args.archive, args.data / "m2", args.data / "m3aux"), flush=True)
    print(surfaces(args.data, args.data / "m3walls"))
