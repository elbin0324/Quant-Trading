"""Generate portable chronological episode panels. No training in this step."""

import argparse
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .m2_sim import extract_day, sessions


def fingerprint():
    digest = hashlib.sha256()
    for name in ("m2_price.py", "m2_sim.py", "m2_batch.py"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


def build(folder, cache, through=2023, workers=3):
    cache.mkdir(parents=True, exist_ok=True)
    days = sessions()
    version = fingerprint()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for year in range(2020, through + 1):
            dates = [d for d in days if d.startswith(str(year))]
            out = cache / f"{year}.jsonl.gz"
            if out.exists():
                with gzip.open(out, "rt") as f:
                    if json.loads(next(f))["code"] != version:
                        raise ValueError(f"Changed engine. Use a new panel directory for {year}.")
                continue
            n = 0
            temp = out.with_suffix(".partial")
            with gzip.open(temp, "wt", compresslevel=4) as f:
                f.write(json.dumps(dict(code=version, days=dates)) + "\n")
                for meta, episodes in pool.map(
                    extract_day, [(folder, d) for d in dates], chunksize=3
                ):
                    f.write(
                        json.dumps([meta, episodes], allow_nan=False, separators=(",", ":")) + "\n"
                    )
                    n += len(episodes)
            temp.replace(out)
            print(f"{year} • {len(dates)} scheduled sessions • {n:,} candidates", flush=True)


def load(cache, through):
    days = {}
    rows = []
    for year in range(2020, through + 1):
        with gzip.open(cache / f"{year}.jsonl.gz", "rt") as f:
            info = json.loads(next(f))
            if info["code"] != fingerprint():
                raise ValueError("Stale batch cache. Generate a fresh one.")
            expected = info["days"]
            for date, line in zip(expected, f, strict=True):
                meta, events = json.loads(line)
                if date != meta["date"] or any(e["date"] != date for e in events):
                    raise ValueError("Misaligned dates in batch")
                days[date] = meta
                rows.extend(events)
    return days, rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tape", type=Path, default=Path("data/m2"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--through", type=int, choices=range(2020, 2027), default=2023)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    build(args.tape, args.cache, args.through, args.workers)
