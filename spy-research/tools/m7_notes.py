"""Generate a local, self-contained X case study from checked statements and minute ranges."""

import argparse
import html
import json
import re
import subprocess
from pathlib import Path

from tools.m7_call_check import CASES, ROOT, clock, label, run, session

CARDS = [
    (
        2132851121639321910,
        "Retest from below",
        700,
        695,
        45,
        "The next full minute traded above 700 but closed below it. Price reached 695 at 10:13.",
    ),
    (
        2132907771943063868,
        "Right level, difficult path",
        6967,
        None,
        150,
        "March ES rose 27.50 points from the 13:37 open before it reached 6,967 at 15:56.",
    ),
    (
        2133215527916933506,
        "Rejection failed",
        690,
        685,
        90,
        "The 10:05 close was above 690. The later post revised the range to 687–688.",
    ),
    (
        2133575023956730108,
        "Strength through resistance",
        710,
        715,
        130,
        "SPY reached 715 at 11:33. At 11:34 he explicitly declined to short against the trend.",
    ),
]


def card(prices, pid, title, pivot, objective, length, note):
    d = clock(pid)
    symbol = next(symbol for k, symbol, _ in CASES if k == pid)
    bars = session(prices, symbol, d.date())
    start = d.hour * 60 + d.minute + 1
    last = min(959, start + length - 1)
    levels = [pivot] if objective is None else [pivot, objective]
    # Compute five-minute ranges beginning with the first complete minute.
    data = []
    for i in range(start, last + 1, 5):
        j = min(i + 4, last)
        data.append(
            (
                i,
                j,
                min(bars[k][2] for k in range(i, j + 1)),
                max(bars[k][1] for k in range(i, j + 1)),
                bars[j][3],
            )
        )
    low = min(min(t[2] for t in data), min(levels))
    high = max(max(t[3] for t in data), max(levels))

    def y(v):
        return round(166 - 142 * (v - low) / (high - low), 1)

    def x(i):
        return round(14 + (i + 0.5) * 382 / len(data), 1)

    elements = []
    for v in levels:
        yy = y(v)
        elements.append(
            f'<path d="M8,{yy}H400" stroke="#b46818" stroke-dasharray="5 3"/><text x="407" y="{yy + 5}" fill="#874413">{v:,}</text>'
        )
    for i, (left, right, lo, hi, c) in enumerate(data):
        elements.append(
            f'<path d="M{x(i)},{y(lo)}V{y(hi)}" stroke="#a9cbd3" stroke-width="6"><title>{label(left)}–{label(right)} ET · {lo:,.2f} to {hi:,.2f}</title></path>'
        )
    line = " ".join(f"{x(i)},{y(t[4])}" for i, t in enumerate(data))
    elements.append(f'<polyline points="{line}" fill="none" stroke="#005b6a" stroke-width="2.6"/>')
    elements.append(
        f'<text x="8" y="194">{label(start)}</text><text x="398" text-anchor="end" y="194">{label(last)}</text>'
    )
    return f"""<section><small>{symbol} · DEC {d.day} · {d:%H:%M:%S} ET</small>
    <h3><a href="{ROOT}{pid}">{title}</a></h3>
    <svg viewBox="0 0 468 204" role="img" aria-label="{html.escape(note)}">{"".join(elements)}</svg>
    <p>{note}</p></section>"""


def render(prices, posts, out):
    evidence = json.loads((out / "calls.json").read_bytes())
    if evidence != run(prices, posts):
        raise ValueError("Call evidence has changed")
    pages = []
    for key in ("hiesinger", "call-check"):
        part = subprocess.check_output(
            ["pandoc", "--wrap=none", "-f", "gfm", "-t", "html5", f"docs/m7-{key}.md"], text=True
        )
        part = re.sub(r"<colgroup>.*?</colgroup>", "", part, flags=re.S)
        part = part.replace('href="m7-hiesinger.md"', 'href="#posts"').replace(
            'href="m7-call-check.md"', 'href="#checks"'
        )
        part = part.replace(
            '<a href="../tools/m7_call_check.py">price-check program</a>',
            "<code>tools/m7_call_check.py</code>",
        )
        pages.append(
            part.replace("<table>", '<div class="table"><table>').replace(
                "</table>", "</table></div>"
            )
        )
    template = Path("quant/m7_notes.html").read_text()
    charts = "".join(card(prices, *v) for v in CARDS)
    text = (
        template.replace("__CHARTS__", charts)
        .replace("__READING__", pages[0])
        .replace("__EVIDENCE__", pages[1])
    )
    (out / "x-review.html").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prices", type=Path)
    cli.add_argument("posts", type=Path)
    args = cli.parse_args()
    render(args.prices, args.posts, Path("artifacts/model7"))
