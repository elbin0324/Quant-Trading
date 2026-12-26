"""Cache only the extra paired labels, separate from the original model panel."""

import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .m2_batch import load
from .m2_pair import augment, transform


def _paths(args):
    items, folder = args
    for e in items:
        e["features"] = {}
    rows = augment(items, folder)
    return [
        [
            {
                k: r[key][k]
                for k in (
                    "entry",
                    "exit",
                    "entry_s",
                    "exit_s",
                    "reason",
                    "gross",
                    "cost",
                    "net",
                    "delayed",
                )
                if k in r[key]
            }
            for key in ("follow", "fade")
        ]
        for r in rows
    ]


def paired(cache, through, folder):
    days, rows = load(cache, through)
    for year in range(2020, through + 1):
        digest = hashlib.sha256(Path(__file__).with_name("m2_pair.py").read_bytes())
        digest.update((cache / f"{year}.jsonl.gz").read_bytes())
        dates = {d: [] for d in days if d.startswith(str(year))}
        for r in rows:
            if r["date"] in dates:
                dates[r["date"]].append(r)
        for day, events in dates.items():
            if events:
                digest.update((folder / (day + ".npy")).read_bytes())
        key = digest.hexdigest()
        fname = cache / f"{year}-pairs-{key}.json.gz"
        if not fname.exists():
            with ProcessPoolExecutor(max_workers=3) as pool:
                it = pool.map(_paths, [(group, folder) for group in dates.values()], chunksize=4)
                labels = [y for x in it for y in x]
            temp = fname.with_suffix(".partial")
            with gzip.open(temp, "wt", compresslevel=3) as f:
                json.dump(labels, f, allow_nan=False, separators=(",", ":"))
            temp.replace(fname)
            print(f"{year} • {len(labels):,} pairs", flush=True)
        else:
            with gzip.open(fname, "rt") as f:
                labels = json.load(f)
        for r, ab in zip((r for group in dates.values() for r in group), labels, strict=True):
            for name, label in zip(("follow", "fade"), ab, strict=True):
                r[name] = transform(r, name == "fade") | label
    return days, rows
