"""Check dated X statements against subsequent complete minutes. No trading, fitting or scoring."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
CASES = (
    (2132489691094041060, "SPY", (710, 705, 715)),
    (2132490833836577068, "SPY", (707, 705)),
    (2132505467817492490, "ESH27.CME", (7140,)),
    (2132851121639321910, "SPY", (700, 695)),
    (2132887394026164366, "SPY", (693, 690)),
    (2132907771943063868, "ESH27.CME", (6967,)),
    (2132908035505045609, "NQH27.CME", (26139.75, 26139)),
    (2133215527916933506, "SPY", (690, 685)),
    (2133224722338836578, "SPY", (690, 688, 687)),
    (2133575023956730108, "SPY", (705, 710, 715)),
    (2133601646353784999, "SPY", (715,)),
)
ROOT = "https://x.com/AndrewHiesinger/status/"
FILES = {"SPY": "SP_5d.json", "ESH27.CME": "ESH27", "NQH27.CME": "NQH27"}


def clock(post_id):
    ms = (post_id >> 22) + 1288834974657
    return datetime.fromtimestamp(ms / 1000, ET)


def session(folder, symbol, day):
    doc = json.loads((folder / FILES[symbol]).read_bytes())["chart"]["result"][0]
    if doc["meta"]["symbol"] != symbol or doc["meta"]["dataGranularity"] != "1m":
        raise ValueError("Unexpected instrument or bar size")
    bars = {}
    q = doc["indicators"]["quote"][0]
    for i, ts in enumerate(doc["timestamp"]):
        d = datetime.fromtimestamp(ts, ET)
        m = 60 * d.hour + d.minute
        if d.date() != day or not 570 <= m < 960:
            continue
        o, h, lo, c = [round(float(q[k][i]), 4) for k in ("open", "high", "low", "close")]
        if m in bars or d.second or not 0 < lo <= min(o, c) <= max(o, c) <= h:
            raise ValueError("Unexpected minute")
        bars[m] = (o, h, lo, c)
    if list(bars) != list(range(570, 960)):
        raise ValueError("Need every regular session minute")
    return bars


def label(m):
    return f"{m // 60:02d}:{m % 60:02d}" if m is not None else None


def analyze(bars, start, levels):
    q = {m: v for m, v in bars.items() if m >= start}
    first = q[start][0]
    events = {}
    for level in levels:
        hits = [m for m, (_, h, lo, _) in q.items() if lo <= level <= h]
        k = hits[0] if hits else None
        before = [v for m, v in q.items() if k is None or m < k]
        events[str(level)] = dict(
            first=label(k),
            before_low=min((v[2] for v in before), default=None),
            before_high=max((v[1] for v in before), default=None),
        )
    return dict(
        start=label(start),
        open=first,
        low=min(v[2] for v in q.values()),
        high=max(v[1] for v in q.values()),
        last=q[959][3],
        levels=events,
    )


def run(prices, posts):
    studies = []
    for pid, symbol, levels in CASES:
        source = ROOT + str(pid)
        record = json.loads((posts / f"p{pid}").read_bytes())
        if (
            record["url"].lower() != source.lower()
            or record["author_url"].lower() != "https://x.com/andrewhiesinger"
        ):
            raise ValueError("Post identity mismatch")
        d = clock(pid)
        bars = session(prices, symbol, d.date())
        start = d.hour * 60 + d.minute + 1
        studies.append(
            dict(post=source, at=d.isoformat(), symbol=symbol, **analyze(bars, start, levels))
        )
    files = {f: hashlib.sha256((prices / f).read_bytes()).hexdigest() for f in FILES.values()}
    return dict(sources=files, cases=studies)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prices", type=Path)
    cli.add_argument("posts", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.prices, args.posts), indent=2, allow_nan=False))
