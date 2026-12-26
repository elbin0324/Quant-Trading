"""Audit the one-second ES early and ten-minute clocks on identical pilot visits."""

import argparse
import csv
import gzip
import json
from itertools import groupby
from pathlib import Path

from quant import m18_basis as basis
from quant import m18_hold as hold
from tools.m18_basis import pilot


def rebuild(prior, exact, data):
    import numpy as np

    from quant.m12_execution import _tape
    from quant.m15_timing import PATH, _prices

    chosen = hold.selected(list(prior))
    for date, events in groupby(sorted(prior), key=lambda e: e[0]):
        raw = np.load(data / f"{date}.npy", allow_pickle=False)
        t, p = _tape(raw[raw[:, 0] < 82800])
        for key in events:
            _, s, d = key
            r = prior[key]
            visit = float(r["visit"])
            k = int(t.searchsorted(s))
            if t[k] != s or p[k] != visit:
                raise ValueError("Frozen contact missing from one-second tape")
            j = None
            if r["trigger"]:
                trigger = int(float(r["trigger"]))
                j = int(t.searchsorted(trigger))
                if t[j] != trigger or p[j] != float(r["mark"]):
                    raise ValueError("Crossing mismatch")
            prices = iter(_prices(date, t, p, k, j, False))
            for delay in basis.FEES:
                fields = {name: next(prices) for name in PATH}
                entry = None if np.isnan(fields["entry"]) else int((fields["entry"] - visit) * 4)
                row = dict(
                    date=date,
                    s=s,
                    d=d,
                    delay=delay,
                    selected=int(key in chosen),
                    exact=int(exact[(*key, delay)]["basis_gross"] is not None),
                    entry_s=int(fields["entry_s"]) if entry is not None else None,
                    entry_ticks=entry,
                    kind=hold.kind(r, delay),
                )
                for name, field, why in (
                    ("early", "split", "split_reason"),
                    ("fixed", "exit", "reason"),
                ):
                    mark = fields[field]
                    ticks = None if np.isnan(mark) else int((mark - visit) * 4)
                    row[name + "_ticks"] = ticks
                    row[name + "_s"] = int(fields[field + "_s"])
                    row[name + "_reason"] = fields[why]
                    row[name + "_gross"] = hold.gross(d, entry, ticks, fields[why])
                yield row


def run(root, prior, data=None):
    days, events = pilot(prior)
    with gzip.open(prior / "cadence.csv.gz", "rt", newline="") as stream:
        contacts = {
            (r["date"], int(r["s"]), int(r["d"])): r
            for r in csv.DictReader(stream)
            if r["arm"] == "one"
        }
    if sorted(contacts) != [r[:3] for r in events]:
        raise ValueError("Duplicate contacts")
    with (root / "basis.csv").open(newline="") as stream:
        exact = {
            (r["date"], r["s"], r["d"], r["delay"]): r
            for r in map(basis.decode, csv.DictReader(stream))
        }
    dest = root / "hold.csv.gz"
    if data is None:
        with gzip.open(dest, "rt", newline="") as stream:
            rows = list(map(hold.decode, csv.DictReader(stream)))
    else:
        rows = list(rebuild(contacts, exact, data))
    report = hold.study(rows, contacts, exact, days)
    if data is not None:
        from io import StringIO

        buf = StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=hold.FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        dest.write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))
    (root / "hold.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    parser.add_argument("--prior", type=Path, default=Path("artifacts/model15"))
    parser.add_argument("--data", type=Path, default=Path("data/m3_second"))
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    run(args.root, args.prior, args.data if args.rebuild else None)
