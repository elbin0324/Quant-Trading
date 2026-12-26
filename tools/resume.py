"""Read-only handoff check. Python 3.11+ standard library, no network or orders."""

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "research/v29"


def verify(manifest):
    missing, changed, names = [], [], set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        path = ROOT / name
        if name in names or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(f"invalid manifest entry {name}")
        names.add(name)
        if not path.is_file():
            missing.append(name)
            continue
        with path.open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != expected:
                changed.append(name)
    if not names:
        raise ValueError(f"empty manifest {manifest}")
    for label, files in (("missing", missing), ("changed", changed)):
        if files:
            print(f"{manifest.name} | {len(files)} {label} | first examples: {', '.join(files[:3])}")
    return names, missing, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-archive", action="store_true", help="fail on absent local inputs")
    opts = parser.parse_args()
    files, missing, changed = verify(RECORD / "evidence.sha256")
    if missing or changed:
        print("Restore or investigate the frozen evidence before relying on it.")
        return 1
    print(f"Verified {len(files)} frozen evidence files.")
    with (ROOT / "artifacts/model29/recent/summary.csv").open(newline="") as src:
        for row in csv.DictReader(src):
            if row["name"] in {"primary", "combined"} and row["scenario"] == "normal":
                print(
                    f"V29 {row['name']} | {row['start']}–{row['end']} | "
                    f"{row['trades']} trades / {row['days']} days | net USD {float(row['net']):,.2f}"
                )
    inputs, missing, changed = verify(RECORD / "inputs.sha256")
    # Peers missing on a frozen date were deliberately treated as unavailable.
    # Filling a historical hole later can change the original predictions.
    added = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "data/m2").glob("????-??-??.npy")
        if p.name <= "2026-12-18.npy" and p.relative_to(ROOT).as_posix() not in inputs
    )
    if added:
        print(f"Historical peer snapshots added since V29: {len(added)} (first {added[0]})")
    if missing or changed or added:
        print("Evidence-only mode. See HANDOFF.md to restore the private historical replay.")
        return 1 if opts.require_archive or changed or added else 0
    print(f"Verified {len(inputs)} frozen local inputs. Run the archive tests in HANDOFF.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
