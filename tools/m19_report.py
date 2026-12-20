"""Combine V19's explicitly artificial order trace with the V16–18 historical evidence."""

import argparse
import json
from pathlib import Path

from quant.m19 import study
from quant.m19_stream import load
from tools.m17_report import manifest
from tools.m18_report import render as history
from tools.m19_replay import fixture


def demonstration():
    sessions = load(fixture())
    sessions.update(load(fixture("2026-01-16", -1, confirm=False)))
    out = study(sessions, synthetic=True)
    out["source_sha256"] = []
    traces = []
    for i, event in enumerate(out["events"]):
        if event["signal"]["status"] != "ready":
            continue
        watch = event["watch"]
        series = [
            [f.s - watch["s"], f.es, f.bid, f.ask]
            for f in sessions[watch["day"]]
            if -30 <= f.s - watch["s"] <= 80
        ]
        if len(series) != 111:
            raise ArithmeticError("Example price window truncated")
        arms = {}
        for delay, book in out["results"].items():
            a = book["control"]["ledger"][i]
            b = book["challenger"]["ledger"][i]
            if (
                not a["fill"]
                or a["fill"]["net"] is None
                or (b["status"] == "sent") != event["signal"]["confirmed"]
            ):
                raise ArithmeticError("Unexpected example settlement")
            arms[delay] = dict(control=a, challenger=b)
        traces.append(dict(**event, arms=arms, series=series))
    if [e["signal"]["confirmed"] for e in traces] != [True, False]:
        raise ArithmeticError("Both synthetic control cases are needed")
    return out, traces


def render(home):
    history(home)
    root = home / "model19"
    root.mkdir(exist_ok=True)
    full, data = demonstration()
    (root / "synthetic.json").write_text(json.dumps(full, indent=2, allow_nan=False) + "\n")
    template = (Path(__file__).resolve().parents[1] / "quant/m19_report.html").read_text()
    body, js = template.split("<!--SCRIPT-->")
    enc = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    old = (home / "model18/report.html").read_text()
    text = (
        old[: old.index('<div class="hero">')]
        + body
        + old[old.index('<section class="panel" id="execution">') :]
    )
    text = text.replace("Models 16 to 18", "Models 16 to 19").replace("16 – 18", "16 – 19")
    text = text.replace(
        'href="#execution">Execution', 'href="#demo">Prototype</a><a href="#pilot">Replications', 1
    )
    text = text.replace("</script></body>", js.replace("__TRACE__", enc) + "</script></body>")
    (root / "report.html").write_text(text)
    manifest(root)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    render(cli.parse_args().artifacts)
