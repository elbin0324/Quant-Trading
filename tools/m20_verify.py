"""Verify packaged evidence and replay the artificial witnesses without source feeds."""

import csv
import hashlib
import io
import json
from math import isclose
from pathlib import Path

from quant.m20_forecasts import diagnose
from quant.m20_levels import example as interactions
from quant.m20_selection import analyze
from tools import m20_context, m20_eligibility, m20_evidence, m20_replay

ROOT = Path("artifacts/model20")
FILES = {
    "contacts.csv",
    "sessions.csv",
    "context.csv.gz",
    "context.json",
    "eligibility.json",
    "evidence_accounts.csv",
    "evidence_windows.csv",
    "evidence_examples.csv",
    "forecasts.json",
    "levels.json",
    "report.html",
    "selection.json",
    "synthetic.json",
}


def same(expected, value, path):
    """Use tolerance only for float operations. Cash in integer cents must match exactly."""
    if type(expected) is type(value):
        if isinstance(expected, dict) and value.keys() == expected.keys():
            for k, v in expected.items():
                same(v, value[k], path + "." + k)
            return
        if isinstance(expected, list) and len(value) == len(expected):
            for i, (v, y) in enumerate(zip(expected, value, strict=True)):
                same(v, y, f"{path}[{i}]")
            return
        if isinstance(expected, float) and isclose(expected, value, rel_tol=1e-10, abs_tol=1e-10):
            return
        if not isinstance(expected, (dict, list)) and value == expected:
            return
    raise ArithmeticError("Evidence differs at " + path)


def verify():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    manifest = json.loads((ROOT / "sha256.json").read_text())
    if set(manifest) != FILES:
        raise ValueError("Unexpected or missing V20 artifact")
    for name, digest in manifest.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Changed artifact " + name)
    m20_context.run(check=True)
    m20_eligibility.run(check=True)
    accounts, examples = m20_evidence.audit_accounts()
    for name, rows in (
        ("accounts", accounts),
        ("examples", examples),
        ("windows", m20_evidence.audit_v18()),
    ):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        if buf.getvalue() != (ROOT / f"evidence_{name}.csv").read_text():
            raise ArithmeticError("Differing " + name + " evidence")
    replay = m20_replay.example()
    replay["source_sha256"] = []
    report = (ROOT / "report.html").read_text()
    for key, value in (
        ("synthetic", replay),
        ("levels", interactions()),
        ("selection", analyze()),
        ("forecasts", diagnose()),
    ):
        same(json.loads((ROOT / f"{key}.json").read_text()), value, key)
    body = json.JSONDecoder().raw_decode(report.split("const a=", 1)[1])[0]
    for name in ("selection", "eligibility", "forecasts", "context", "levels"):
        same(json.loads((ROOT / f"{name}.json").read_text()), body[name], name)
    same(replay["execution"]["orders"][0], body["witness"], "quote")
    ledger = {}
    with (ROOT / "evidence_accounts.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            if int(row["model"]) > 15:
                ledger.setdefault(row["policy"], {})[row["scenario"]] = row
    same(ledger, body["accounts"], "accounts")
    old = (ROOT.parent / "model19/report.html").read_text()

    def embedded(page):
        return json.JSONDecoder().raw_decode(page.split("const db=", 1)[1])[0]

    same(embedded(old), embedded(report), "history")
    print(
        "V20 derivatives, ranking diagnostics, monthly resampling, synthetic witnesses and displayed data verified."
    )


if __name__ == "__main__":
    verify()
