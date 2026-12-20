"""Combine the separate execution diagnostics and the V16–17 account replays."""

import argparse
import json
from pathlib import Path

from .m17_report import manifest
from .m17_report import render as accounts


def render(home):
    accounts(home)
    path = home / "model18"

    def load(name):
        return json.loads((path / (name + ".json")).read_text())

    passive = load("passive")
    attr = load("attribution")["results"]
    for speed, outcomes in attr.items():
        for label, record in outcomes.items():
            fee = {"primary": "2.47", "fee": "1.22", "stress": "3.72"}[label]
            real = passive["scenarios"][speed][fee]["real"]
            if real["bounds"] != [record[k]["passive_net"] for k in ("lower", "upper")]:
                raise ValueError("Conflicting limits and cash attribution")
            if (
                real["must"] != record["must"]["fills"]
                or real["must"] + real["may"] != record["all"]["fills"]
            ):
                raise ValueError("Inconsistent number of fills")
    data = dict(
        passive=passive["scenarios"],
        coverage=passive["coverage"],
        attr=attr,
        basis=load("basis"),
        hold=load("hold"),
        source=load("source"),
        repeat=load("repeat"),
        risk=load("risk"),
        price=load("persistence")["all"],
    )
    enc = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    p = Path(__file__).resolve().parents[1] / "quant/m18_report.html"
    main, js = p.read_text().split("<!--SCRIPT-->")
    text = (home / "model17/report.html").read_text()
    start = text.index('<div class="hero">')
    end = text.index('<section class="panel" id="account">')
    text = text[:start] + main + text[end:]
    text = text.replace("Model 16 and 17", "Models 16 to 18").replace("16 + 17", "16 – 18")
    text = text.replace(
        '<a href="#account">', '<a href="#execution">Execution</a><a href="#account">', 1
    )
    text = text.replace("</script></body>", js.replace("__STUDY__", enc) + "</script></body>")
    (path / "report.html").write_text(text)
    manifest(path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    render(cli.parse_args().artifacts)
