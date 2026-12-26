"""Separate a published map from a later revision. Case studies, no simulated orders."""

import argparse
import hashlib
import html
import json
import re
from pathlib import Path

from tools.m7_call_check import FILES, ROOT, analyze, clock, label, session

# Hand-coded statements from the linked SPY posts. No entry or stop is inferred.
MAPS = (
    (
        2132489691094041060,
        "Two paths at 710",
        (710, 705, 715),
        "Below 710 could open 705. Holding it could open 715. Both directions were on the table.",
    ),
    (
        2132490833836577068,
        "Downside sequence",
        (707, 705),
        "The follow-up named 707 then 705. Check the high before the first objective.",
    ),
    (
        2132851121639321910,
        "Rejection on a retest",
        (700, 695),
        "Watch a failed recovery of 700, with negative exposure at 695. The next minute touched 700 and closed below it.",
    ),
    (
        2132887394026164366,
        "Lunch break",
        (693, 690),
        "Losing 693 could lead to 690, with a warning about low volume. The destination took hours.",
    ),
    (
        2133215527916933506,
        "Conditional downside",
        (690, 685),
        "He wanted rejection at 690 and persistent selling toward 685. He later acknowledged the rejection failed.",
    ),
    (
        2133224722338836578,
        "Updated downside",
        (690, 688, 687),
        "After 690 failed to reject, he watched for a move back under it toward 687–688. This is a new scenario.",
    ),
    (
        2133575023956730108,
        "Upside sequence",
        (705, 710, 715),
        "705 support, 710 potential resistance, 715 second target. He cited semiconductor strength.",
    ),
    (
        2133601646353784999,
        "Declined the short",
        (715,),
        "After the first touch he noted possible chop but explicitly declined to short into strength.",
    ),
    (
        2133942909670232510,
        "Range expectation",
        (715, 721),
        "He expected range activity with 715 support and 721 resistance. A touch of resistance does not mean the range held.",
    ),
    (
        2133960226420175262,
        "Second resistance",
        (725,),
        "He mentioned a second resistance in a reply and said he had taken no positions. SPY had already traded there.",
    ),
    (
        2133960463109247078,
        "At the upper level",
        (725,),
        "At 725 he raised possible resistance at the largest absolute gamma exposure. This is commentary on arrival.",
    ),
    (
        2134002771791954363,
        "Afternoon proximity",
        (725,),
        "He expected some time near 725. A proximity claim depends on how wide a zone counts as near.",
    ),
    (
        2134005231763800543,
        "Afternoon update",
        (725,),
        "He noted a break past the level and interpreted trading nearby as pinning. Keep this separate from the morning map.",
    ),
)


def verify(path, pid, levels):
    raw = path.read_bytes()
    obj = json.loads(raw)
    if (
        obj["url"].lower() != (ROOT + str(pid)).lower()
        or obj["author_url"].lower() != "https://x.com/andrewhiesinger"
    ):
        raise ValueError("Unexpected post or author")
    body = html.unescape(re.sub("<[^>]+>", "", obj["html"].split("</p>")[0]))
    if any(str(k) not in body for k in levels) and pid not in (
        2133224722338836578,
        2134005231763800543,
    ):
        raise ValueError("Review the cited levels again")
    return hashlib.sha256(raw).hexdigest()


def describe(bars, start, levels):
    item = analyze(bars, start, levels)
    item["minutes"] = 960 - start
    for k in levels:
        v = item["levels"][str(k)]
        touch = next((m for m, (_, h, low, _) in bars.items() if low <= k <= h), None)
        v.update(
            regular_first=label(touch),
            close_above=label(next((m for m in range(start, 960) if bars[m][3] > k), None)),
            close_below=label(next((m for m in range(start, 960) if bars[m][3] < k), None)),
        )
    return item


def run(folder):
    studies = []
    paths = {}
    for pid, name, levels, summary in MAPS:
        digest = verify(folder / f"p{pid}", pid, levels)
        dt = clock(pid)
        bars = session(folder, "SPY", dt.date())
        day = dt.date().isoformat()
        start = 60 * dt.hour + dt.minute + 1
        study = describe(bars, start, levels)
        # Short display series of sampled 5-minute changes from the regular open.
        paths[day] = dict(
            open=bars[570][0],
            change=[round(bars[m][3] - bars[570][0], 3) for m in range(574, 960, 5)],
        )
        if pid == 2133942909670232510:
            study["inside"] = sum(715 <= bars[m][3] <= 721 for m in range(start, 960))
        if pid == 2134002771791954363:
            study["near30"] = {
                str(w): sum(abs(bars[m][3] - 725) <= w for m in range(start, start + 30))
                for w in (0.5, 1, 2)
            }
        studies.append(
            dict(
                post=ROOT + str(pid),
                sha256=digest,
                name=name,
                summary=summary,
                at=dt.isoformat(),
                **study,
            )
        )
    return dict(
        cases=studies,
        paths=paths,
        price_sha256=hashlib.sha256((folder / FILES["SPY"]).read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, default=Path("artifacts/model15/calls.json"))
    args = cli.parse_args()
    args.out.write_text(json.dumps(run(args.folder), allow_nan=False, indent=2) + "\n")
