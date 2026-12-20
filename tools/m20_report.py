"""Compose the offline V20 diagnosis with the historical walkthroughs."""

import argparse
import csv
import json
from pathlib import Path

from quant.m20_levels import example as interactions
from tools.m17_report import manifest
from tools.m19_report import render as history
from tools.m20_replay import example


def save(path, data):
    path.write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")


def render(home):
    history(home)
    base = home / "model20"
    report = example()
    report["source_sha256"] = []
    save(base / "synthetic.json", report)
    witness = report["execution"]["orders"][0]
    if witness["sampled_trigger_reason"] != "target" or witness["packet_touch"]["reason"] != "stop":
        raise ArithmeticError("Unexpected barrier check")
    data = {
        k: json.loads((base / f"{k}.json").read_text())
        for k in ("eligibility", "forecasts", "selection", "context")
    }
    with (base / "evidence_accounts.csv").open(newline="") as f:
        revised = [r for r in csv.DictReader(f) if int(r["model"]) > 15]
    accounts = {}
    for line in revised:
        name, case = line["policy"], line["scenario"]
        stats = data["selection"]["policies"][name][case]
        if (
            float(line["net_usd"]) != stats["net"]
            or line["embedded_time_on_boundaries"] != "0"
            or float(line["ex_best_year_usd"]) != stats["without_best_year"]
            or int(line["n"]) != stats["n"]
        ):
            raise ArithmeticError("Report and recalculated settlements differ")
        accounts.setdefault(name, {})[case] = line
    if len(revised) != 30 or len(accounts) != 15:
        raise ArithmeticError("Expected the complete 15-policy study")
    levels = interactions()
    save(base / "levels.json", levels)
    data.update(accounts=accounts, witness=witness, levels=levels)
    body, js = (
        (Path(__file__).resolve().parents[1] / "quant/m20_report.html")
        .read_text()
        .split("<!--SCRIPT-->")
    )
    packed = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    previous = (home / "model19/report.html").read_text()
    html = (
        previous[: previous.index('<div class="hero">')]
        + body
        + previous[previous.index('<section class="panel" id="demo">') :]
    )
    html = html.replace("Models 16 to 19", "Models 16 to 20").replace("16 – 19", "16 – 20")
    html = html.replace(
        '<a href="#demo">Prototype</a><a href="#pilot">Replications</a>',
        '<a href="#activity">Coverage</a><a href="#skill">ML</a><a href="#robust">Risk</a><a href="#orders">Timing</a>',
    )
    html = html.replace("</script></body>", js.replace("__AUDIT__", packed) + "</script></body>")
    (base / "report.html").write_text(html)
    manifest(base)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    render(cli.parse_args().artifacts)
