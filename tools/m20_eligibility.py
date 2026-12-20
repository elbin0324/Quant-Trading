"""ES observation support on three historical V18 samples. No MES proxy, orders or P&L."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from quant.m19 import Frame
from quant.m19_signal import HORIZON, LAST_OFFSET, decide

FEATURES = (
    "short_bar",
    "ma5",
    "ma15",
    "vol_ratio",
    "prior_15m",
    "pivot_in_history",
    "origin_in_history",
    "prior_response",
    "response_includes_pivot",
    "response_before_origin",
    "response_after_confirmation",
    "same_radius",
)
STATUS = (
    "interrupted_before",
    "interrupted_after",
    "expired_before",
    "expired_after",
    "favorable",
    "past_pivot",
    "es_recovered",
)


def _prior(root):
    repeated = json.loads((root / "repeat.json").read_text())
    days = {"pilot": json.loads((root / "hold.json").read_text())["days"]}
    days.update({key: repeated[key]["days"] for key in ("tbbo", "july")})
    prior = {}
    for file in ("hold", "repeat"):
        with gzip.open(root / (file + ".csv.gz"), "rt", newline="") as stream:
            for r in csv.DictReader(stream):
                # Use a single copy of each visit, reading only identity and reservation.
                if r["delay"] == "6":
                    key = r.get("source", "pilot"), r["date"], int(r["s"]), int(r["d"])
                    if key in prior:
                        raise ValueError("Duplicate V18 contact")
                    prior[key] = int(r["selected"])
    return days, prior


def _frames(file):
    import numpy as np

    raw = np.load(file, allow_pickle=False)
    if raw.ndim != 2 or raw.shape[1] < 3:
        raise ValueError("Expected session seconds, ES last and volume")
    seconds, es, size = raw[:, :3].T
    if (
        not np.isfinite(raw[:, :3]).all()
        or not len(seconds)
        or (np.diff(seconds) <= 0).any()
        or seconds[0] < 1
        or seconds[-1] > 82800
        or (seconds % 1).any()
        or (es % 0.25).any()
        or (size % 1).any()
        or (es <= 0).any()
        or (size <= 0).any()
    ):
        raise ValueError("Invalid ES clock or marks")
    stream = []
    for s, price, count in zip(seconds, es, size, strict=True):
        s = int(s)
        if s == 82800:
            break
        if stream:
            stream.extend(Frame(t) for t in range(stream[-1].s + 1, s))
        stream.append(Frame(s, int(price * 4), int(count)))
    return stream


def _clock(frames, w, q):
    # MES is absent by construction. Only the ES decision instant is recoverable.
    if q.decision_s is not None:
        mark = frames[q.decision_s - frames[0].s].es
        return ("es_recovered" if w.d * (w.pivot - mark) > 0 else "past_pivot"), None, None
    if q.status == "favorable":
        return "favorable", None, None
    suffix = "before" if q.adverse_s is None else "after"
    if q.status == "expired":
        return "expired_" + suffix, None, None
    if q.status != "missing":
        raise ValueError("Unexpected non-ES evidence")
    i = w.s - frames[0].s
    while i < len(frames) and frames[i].es is not None:
        i += 1
    missing = frames[0].s + i
    if not w.s < missing <= w.s + LAST_OFFSET:
        raise ValueError("Interruption outside the search window")
    # Only a retrospective duration may inspect subsequent presence. A truncated
    # tape has no known length. The search remains terminated at the first gap.
    j = i
    while j < len(frames) and frames[j].es is None:
        j += 1
    return "interrupted_" + suffix, missing, j - i if j < len(frames) else None


def _rebuild(data, days, prior):
    from quant.m19_context import describe
    from quant.m19_stream import watches
    from quant.m20_journal import _availability, _formations

    contacts, sessions = [], []
    for source, dates in days.items():
        folder = data / "m3_second" if source == "pilot" else data / "m18_ticks" / source
        for day in dates:
            frames = _frames(folder / (day + ".npy"))
            found = sorted(watches(day, frames), key=lambda w: (w.s, w.d))
            history = _formations(day, frames, found) if found else {}
            free = reserved = recoveries = 0
            for w in found:
                q = decide(w, frames)
                disposition, missing, gap = _clock(frames, w, q)
                ctx = describe(w, q, frames)
                formation = history[w.s, w.d]
                response = _availability(w, frames, formation, ctx)["previous"]
                keep = int(w.s >= free)
                if keep:
                    free = w.s + HORIZON
                    reserved += 1
                    recoveries += int(disposition == "es_recovered")
                short, averages = ctx["short_bar"], ctx["averages"]
                previous = ctx["previous_response"]["observed_seconds"]
                excess = None
                if disposition == "es_recovered":
                    excess = w.b - (w.b + 3) // 4 - ctx["pivot_distance_ticks"]
                contacts.append(
                    dict(
                        source=source,
                        date=day,
                        contact_s=w.s,
                        side=w.d,
                        reserved=keep,
                        v18_reserved=prior.get((source, day, w.s, w.d)),
                        disposition=disposition,
                        b_ticks=w.b,
                        ma5=int(averages["sma_5m"]["price"] is not None),
                        ma15=int(averages["sma_15m"]["price"] is not None),
                        vol_ratio=int(
                            short is not None and short["volume_vs_previous_five"] is not None
                        ),
                        prior_s=previous,
                        short_bar=int(short is not None),
                        prior_15m=int(previous >= 900),
                        pivot_in_history=int(response["pivot_in_lookback"]),
                        origin_in_history=int(w.s - previous <= formation["origin_s"]),
                        prior_response=int(response["completed"] > 0),
                        response_includes_pivot=int(response["includes_pivot"]),
                        response_before_origin=int(response["before_origin"] > 0),
                        response_after_confirmation=int(response["after_confirmation"] > 0),
                        same_radius=int(response["same_radius"]),
                        first_missing_s=missing,
                        gap_seconds=gap,
                        recovery_excess_ticks=excess,
                    )
                )
            sessions.append(
                dict(
                    source=source,
                    date=day,
                    observed_es_seconds=sum(f.es is not None for f in frames),
                    contacts=len(found),
                    reserved=reserved,
                    recoveries=recoveries,
                )
            )
    return contacts, sessions


def _summarize(rows, dates):
    reserved = [r for r in rows if r["reserved"]]
    recovered = [r for r in reserved if r["disposition"] == "es_recovered"]
    all_recovered = [r for r in rows if r["disposition"] == "es_recovered"]
    counts = Counter(r["disposition"] for r in reserved)
    interrupted = counts["interrupted_before"] + counts["interrupted_after"]
    gaps = Counter(r["gap_seconds"] for r in reserved if r["gap_seconds"] is not None)
    hist = Counter(r["recoveries"] for r in dates)
    excess = Counter(r["recovery_excess_ticks"] for r in recovered)
    return dict(
        dates=len(dates),
        observed_es_seconds=sum(r["observed_es_seconds"] for r in dates),
        contacts=len(rows),
        reserved=len(reserved),
        reserved_same_radius=sum(r["same_radius"] for r in reserved),
        interrupted=interrupted,
        favorable=counts["favorable"],
        expired=counts["expired_before"] + counts["expired_after"],
        recoveries=len(recovered),
        recovery_dates=len(dates) - hist[0],
        recoveries_with_overlap=len(all_recovered),
        recovery_dates_with_overlap=len({r["date"] for r in all_recovered}),
        status={key: counts[key] for key in STATUS},
        recovery_hist={str(k): v for k, v in sorted(hist.items())},
        recovery_excess_hist={str(k): v for k, v in sorted(excess.items())},
        gap_hist={str(k): v for k, v in sorted(gaps.items())},
        gap_censored=interrupted - sum(gaps.values()),
        features={key: sum(r[key] for r in recovered) for key in FEATURES},
    )


def _validate(contacts, sessions, days, prior):
    if [(r["source"], r["date"]) for r in sessions] != [
        (k, d) for k, ds in days.items() for d in ds
    ]:
        raise ValueError("Calendar differs from V18")
    old = prior.copy()
    groups = defaultdict(list)
    for r in contacts:
        k, d, s, side = r["source"], r["date"], r["contact_s"], r["side"]
        if r["reserved"] not in (0, 1) or not (
            r["reserved"] == r["v18_reserved"] == old.pop((k, d, s, side), None)
        ):
            raise ValueError("Visit or reservation differs from V18")
        groups[k, d].append(r)
        kind, missing, gap = r["disposition"], r["first_missing_s"], r["gap_seconds"]
        excess = r["recovery_excess_ticks"]
        if (
            kind not in STATUS
            or not 0 <= r["prior_s"] <= 1800
            or r["b_ticks"] <= 0
            or (kind == "es_recovered") != (excess is not None)
            or (excess is not None and not 0 <= excess < r["b_ticks"] - (r["b_ticks"] + 3) // 4)
            or kind.startswith("interrupted") != (missing is not None)
            or (missing is not None and not s < missing <= s + LAST_OFFSET)
            or (gap is not None and (missing is None or gap <= 0))
            or any(r[f] not in (0, 1) for f in FEATURES)
            or r["response_includes_pivot"] > min(r["prior_response"], r["pivot_in_history"])
            or r["origin_in_history"] > r["pivot_in_history"]
            or r["prior_15m"] != int(r["prior_s"] >= 900)
        ):
            raise ValueError("Invalid observation support")
    if old:
        raise ValueError("Missing V18 visits")
    for r in sessions:
        block = groups.pop((r["source"], r["date"]), [])
        free = 0
        for v in sorted(block, key=lambda v: (v["contact_s"], v["side"])):
            if v["reserved"] != int(v["contact_s"] >= free):
                raise ValueError("Overlapping or omitted reservation")
            if v["reserved"]:
                free = v["contact_s"] + HORIZON
        keep = [v for v in block if v["reserved"]]
        if (
            len(block) != r["contacts"]
            or len(keep) != r["reserved"]
            or sum(v["disposition"] == "es_recovered" for v in keep) != r["recoveries"]
            or not 0 < r["observed_es_seconds"] < 82800
        ):
            raise ValueError("Inconsistent session counts")
    if groups:
        raise ValueError("Visits outside the recorded dates")
    return {
        name: _summarize(
            [r for r in contacts if name == "total" or r["source"] == name],
            [r for r in sessions if name == "total" or r["source"] == name],
        )
        for name in (*days, "total")
    }


def _read(file):
    with file.open(newline="") as f:
        return [
            {
                k: v if k in {"source", "date", "disposition"} else int(v) if v else None
                for k, v in row.items()
            }
            for row in csv.DictReader(f)
        ]


def run(
    root=Path("artifacts/model20"),
    prior=Path("artifacts/model18"),
    data=Path("data"),
    *,
    check=False,
):
    days, visits = _prior(prior)
    files = [root / "contacts.csv", root / "sessions.csv"]
    target = root / "eligibility.json"
    if check:
        tables = [_read(file) for file in files]
    else:
        tables = _rebuild(data, days, visits)
    report = _validate(*tables, days, visits)
    if check:
        if report != json.loads(target.read_text()):
            raise ArithmeticError("Eligibility summary disagrees with contact records")
    else:
        root.mkdir(parents=True, exist_ok=True)
        for file, rows in zip(files, tables, strict=True):
            with file.open("w", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
        target.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify supplied derivatives only.")
    print(json.dumps(run(check=parser.parse_args().check)["total"], indent=2))
