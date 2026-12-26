"""Preregister and replay paired map observations. No connections or orders."""

import argparse
import json
from pathlib import Path

from quant.m15_map import SESSION, freeze, replay


def example():
    """Artificial prices, known submission clocks and one deliberately quiet map."""
    day = dict(
        date="2025-02-03",
        start_s=55800,
        end_s=55889,
        es_contract="ESH2025",
        mes_contract="MESH2025",
    )
    stamps = dict(published="2025-02-03T14:20:00Z", received="2025-02-03T14:20:01Z")
    plan = [
        dict(
            **day,
            price=dict(source="fixture-price", levels=[4980, 5000, 5020], **stamps),
            exposure=dict(source="fixture-exposure", levels=[4960, 4980, 5000], **stamps),
        )
    ]
    quotes = []
    for offset, value in enumerate([4997] * 30 + [4999, 4998] + [4998] * 58):
        s = day["start_s"] + offset
        quotes.append(
            dict(
                s=s,
                es_s=s,
                mes_s=s,
                es_received_s=s,
                mes_received_s=s,
                es=value,
                bid=value - 0.25,
                ask=value,
            )
        )
    return plan, [dict(**{k: day[k] for k in SESSION}, quotes=quotes)]


def fixture():
    from datetime import datetime

    plan, tapes = example()
    receipt = freeze(plan, now=datetime.fromisoformat("2025-02-03T14:25:00Z"))
    result = replay(receipt, tapes, now=datetime.fromisoformat("2025-02-03T15:00:00Z"))
    return dict(synthetic=True, receipt=receipt, result=result)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fixture", action="store_true")
    action.add_argument("--freeze", nargs=2, metavar=("PLAN", "RECEIPT"))
    action.add_argument("--run", nargs=2, metavar=("RECEIPT", "OBSERVATIONS"))
    args = parser.parse_args()
    if args.freeze:
        plan, dest = args.freeze
        receipt = freeze(_read(plan))
        with Path(dest).open("x", encoding="utf-8") as output:
            output.write(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
        print(receipt["sha256"])
    else:
        result = fixture() if args.fixture else replay(*map(_read, args.run))
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
