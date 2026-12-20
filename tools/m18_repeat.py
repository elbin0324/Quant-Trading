"""Run the locked V15 level detector on the two additional one-second ES archives."""

import argparse
import csv
import gzip
import json
from io import StringIO
from math import isnan
from pathlib import Path

from quant import m18_hold as hold
from quant import m18_repeat as repeat


def event_rows(source, contacts):
    """Compress prices to tick changes around the visit mark."""
    chosen = hold.selected([(r.date, int(r.s), int(r.d)) for r in contacts])
    rows = []
    for r in contacts:
        day, s, d = r.date, int(r.s), int(r.d)
        trigger = None if isnan(r.trigger) else int(r.trigger)
        rule = None if trigger is None else int(r.rule)
        features = dict(
            source=source,
            date=day,
            s=s,
            d=d,
            selected=int((day, s, d) in chosen),
            quality=r.quality,
            origin_s=int(r.origin_s),
            pivot_s=int(r.pivot_s),
            turn_s=int(r.turn_s),
            excursion_ticks=int(4 * r.excursion),
            offset_ticks=int(4 * (r.visit - r.level)),
            trigger_s=trigger,
            rule=rule,
            trigger_ticks=None if trigger is None else int(4 * (r.mark - r.visit)),
        )
        for prefix, lag in (("n_", 6), ("z_", 12)):
            item = dict(
                features, delay=lag, kind=hold.kind(dict(trigger=trigger, rule=rule, s=s, d=d), lag)
            )
            for label, field in (("entry", "entry"), ("early", "split"), ("fixed", "exit")):
                t = getattr(r, prefix + field + "_s")
                mark = getattr(r, prefix + field)
                item[label + "_s"] = None if isnan(t) else int(t)
                item[label + "_ticks"] = None if isnan(mark) else int(4 * (mark - r.visit))
                if label != "entry":
                    why = "split_reason" if label == "early" else "reason"
                    reason = getattr(r, prefix + why)
                    item[label + "_reason"] = reason
                    item[label + "_gross"] = hold.gross(
                        d, item["entry_ticks"], item[label + "_ticks"], reason
                    )
            rows.append(item)
    return rows


def rebuild(tick_dir, data):
    from quant import m15_learn, m15_timing, m18_ticks
    from quant.m2_sim import sessions
    from quant.m5_quality import roll_window

    scheduled = set(sessions())
    rows, coverage = [], {}
    for source in repeat.SOURCES:
        coverage[source] = {}
        for day, raw in m18_ticks.tapes(tick_dir, source):
            raw = raw[raw[:, 0] < 82800]
            status = (
                "closed" if day not in scheduled else "roll" if roll_window(day) else "included"
            )
            item = coverage[source][day] = dict(
                status=status, marks=len(raw), first=0, instant=0, eligible=0
            )
            if status != "included" or not len(raw):
                continue
            # Only ES time and mark enter the V15 detector and its consistency checks.
            visits = m15_timing.visits(day, raw[:, :2], data=data, seconds=True)
            first = int(visits.stage.eq(1).sum())
            if not first:
                continue
            accepted = m15_learn.initial_visits(visits)
            item.update(first=first, instant=first - len(accepted), eligible=len(accepted))
            rows.extend(event_rows(source, list(accepted.itertuples(index=False))))
    return rows, coverage


def run(root, tick_dir=None, data=Path("data")):
    file = root / "repeat.csv.gz"
    target = root / "repeat.json"
    ticks = json.loads((root / "ticks.json").read_text())
    if tick_dir is not None:
        rows, coverage = rebuild(tick_dir, data)
    else:
        with gzip.open(file, "rt", newline="") as stream:
            rows = [repeat.decode(r) for r in csv.DictReader(stream)]
        saved = json.loads(target.read_text())
        coverage = {k: v["coverage"] for k, v in saved.items()}
    report = repeat.study(rows, coverage, ticks)
    if tick_dir is None:
        if report != saved:
            raise ValueError("Published repeat comparison mismatch")
    else:
        buf = StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=repeat.FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        file.write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))
        target.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--ticks", type=Path, default=Path("data/m18_ticks"))
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    run(args.root, args.ticks if args.rebuild else None, args.data)
