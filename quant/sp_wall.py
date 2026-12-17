"""Inspect SPY strike concentrations from local IBKR option captures. No broker connection."""

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from .spy_options_ibkr import _HEADER, _MAX_CONTRACTS, _MAX_MODEL_SECONDS

_NY = ZoneInfo("America/New_York")
_OI = "open_interest"
_GAMMA = "gamma_usd_1pct"
_MAX_CAPTURE_AGE = 60
_NOTES = [
    "Only the selected SPY listings are covered. Missing data can change the rankings.",
    "Gamma is unsigned. Open interest has no verified effective date or dealer sign.",
    "These levels do not establish hedge flows, support or resistance.",
]


@dataclass(frozen=True)
class Quote:
    contract_id: int
    oi: int | None
    gamma: Decimal | None


@dataclass
class Snapshot:
    asof: datetime
    started: datetime
    spot: Decimal
    quotes: dict[tuple[str, str, Decimal], Quote]
    coverage: dict


def _time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Timestamps require a UTC offset or Z.")
    return stamp.astimezone(UTC)


def _number(value, field, *, positive=False):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(value)):
        raise ValueError(f"Expected a nonnegative decimal for {field}.")
    n = Decimal(str(value))
    if n >= 2**31 - 1 or (positive and not n):
        raise ValueError(f"Invalid {field}.")
    return n


def _key(row):
    expiry, right = row["expiry"], row["right"]
    strike = _number(row["strike"], "strike", positive=True)
    if right not in ("C", "P") or strike * 1000 != int(strike * 1000):
        raise ValueError("Expected C or P and a strike in thousandths.")
    return expiry, right, strike


def _quote(row, item, started, asof):
    fields = _HEADER[4:7]
    missing = {f"missing_{f}" for f in fields if row[f] == ""}
    flags = set(item["flags"])
    if not missing <= flags or any(f"missing_{f}" in flags and row[f] for f in fields):
        raise ValueError("Field coverage disagrees with the audit.")
    if len(missing) < len(fields) and (
        item["market_data_type"] != 1
        or set(item["ibkr_errors"]) - {10090, 10091}
        or flags - missing - {"stale_model"}
    ):
        raise ValueError("Measurements from an unverified option stream.")

    oi = gamma = None
    if row[_OI]:
        number = _number(row[_OI], _OI)
        if number != int(number) or not started <= _time(item["open_interest_received"]) <= asof:
            raise ValueError("Invalid open interest or receipt time.")
        oi = int(number)
    if row["gamma"] or row["iv"]:
        received = _time(item["model_received"])
        if (
            "stale_model" in flags
            or received < started
            or not 0 <= (asof - received).total_seconds() <= _MAX_MODEL_SECONDS
        ):
            raise ValueError("Stale or mistimed IBKR model data.")
        if row["iv"]:
            _number(row["iv"], "iv", positive=True)
        if row["gamma"]:
            gamma = _number(row["gamma"], "gamma")
    return Quote(item["conId"], oi, gamma)


def _validate_audit(audit, schedule):
    if (
        audit["underlying"] != "SPY"
        or audit["underlying_conId"] != 756733
        or audit["exchange"] != "SMART"
        or audit["multiplier"] != 100
        or audit["max_model_age_seconds"] != _MAX_MODEL_SECONDS
    ):
        raise ValueError("Expected a standard 100-share SPY capture.")
    started, asof = _time(audit["started"]), _time(audit["asof"])
    trade = _time(audit["spot_last_trade"])
    day = asof.astimezone(_NY).date()
    session = schedule[(schedule.open <= started) & (asof < schedule.close)]
    if started > asof or len(session) != 1:
        raise ValueError("Capture outside a single XNYS core session.")
    if not -2 <= (asof - trade).total_seconds() <= 30:
        raise ValueError("Stale or mistimed SPY last trade.")
    spot = _number(audit["spot"], "spot", positive=True)
    if not Decimal(".001") <= spot < 10000:
        raise ValueError("SPY spot outside the supported price range.")
    low = _number(audit["strike_min"], "strike_min", positive=True)
    high = _number(audit["strike_max"], "strike_max", positive=True)
    metadata = {_key(item): item for item in audit["contracts"]}
    ids = {item["conId"] for item in metadata.values()}
    count = audit["selected_contracts"]
    if not (
        0 < count <= _MAX_CONTRACTS
        and len(ids) == len(metadata) == len(audit["contracts"]) == count
        and all(type(cid) is int and cid > 0 for cid in ids)
        and Decimal(".001") <= low <= high < 10000
        and sorted({key[0] for key in metadata}) == audit["expiries"]
        and all(0 <= (date.fromisoformat(d) - day).days <= 30 for d in audit["expiries"])
    ):
        raise ValueError("Invalid or duplicate SPY listings, expiries or strike range.")

    return started, asof, spot, low, high, metadata


def _read(path, schedule):
    audit = json.loads(path.with_suffix(".audit.json").read_text(encoding="utf-8"))
    started, asof, spot, low, high, metadata = _validate_audit(audit, schedule)
    quotes, counts = {}, Counter()
    gaps = set()
    excluded = 0
    with path.open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        if rows.fieldnames != _HEADER:
            raise ValueError("Expected the quant.spy_options_ibkr CSV header.")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError("Incomplete or malformed CSV row.")
            key = expiry, side, strike = _key(row)
            if (
                key in quotes
                or key not in metadata
                or not low <= strike <= high
                or row["asof"] != audit["asof"]
                or row["spot"] != audit["spot"]
            ):
                raise ValueError("Duplicate contract or mismatched CSV and audit.")
            opposite = expiry, "P" if side == "C" else "C", strike
            if opposite not in metadata:
                gaps.add(opposite)
            for field in _HEADER[4:7]:
                counts[field] += int(bool(row[field]))
            item = metadata[key]
            quote = _quote(row, item, started, asof)
            # Asynchronous models can refer to materially different SPY prices.
            if quote.gamma is not None:
                price = item["model_underlying_price"]
                if price is None or abs(_number(price, "model spot") / spot - 1) > Decimal(".01"):
                    quote = Quote(quote.contract_id, quote.oi, None)
                    excluded += 1
            quotes[key] = quote

    partial = bool(gaps) or any(m["flags"] or m["ibkr_errors"] for m in metadata.values())
    if not counts[_OI]:
        raise ValueError("No reported open interest.")
    if (
        len(quotes) != len(metadata)
        or dict(counts) != audit["contracts_with_data"]
        or gaps != {_key(row) for row in audit["missing_counterparts"]}
        or audit["status"] != ("partial" if partial else "all_selected_fields_received")
    ):
        raise ValueError("Incomplete CSV or coverage disagrees with the audit.")
    coverage = {
        k: audit[k]
        for k in (
            "asof",
            "started",
            "spot_last_trade",
            "status",
            "expiries",
            "selected_contracts",
            "contracts_with_data",
        )
    }
    coverage.update(
        spot=spot,
        strike_min=low,
        strike_max=high,
        missing_counterparts=len(gaps),
        gamma_excluded_model_spot=excluded,
    )
    return Snapshot(asof, started, spot, quotes, coverage)


def _load(path, schedule):
    try:
        return _read(path, schedule)
    except (ValueError, TypeError, KeyError, csv.Error, OverflowError) as exc:
        raise ValueError(f"Invalid capture {path}. {exc}") from exc


def _dollar_gamma(oi, gamma, spot):
    # IBKR's gamma is delta change per USD, for one share.
    return oi * gamma * 100 * spot**2 * Decimal(".01")


def _weights(snapshot, side, measure):
    values = {}
    for key, quote in snapshot.quotes.items():
        if key[1] != side or quote.oi is None:
            continue
        if measure == _OI:
            values[key] = quote.oi
        elif quote.gamma is not None:
            values[key] = _dollar_gamma(quote.oi, quote.gamma, snapshot.spot)
    return values


def _levels(weights):
    totals = defaultdict(int)
    for (_, _, strike), weight in weights.items():
        totals[strike] += weight
    return dict(totals)


def _summary(levels):
    total = sum(levels.values()) if levels else None
    peak = max(levels.values(), default=None)
    strikes = sorted(k for k, v in levels.items() if peak and v == peak)
    return dict(
        total=total, peak=peak, peak_share=peak / total if total else None, wall_strikes=strikes
    )


def _shift(before, after):
    old, new = before["wall_strikes"], after["wall_strikes"]
    if len(old) == len(new) == 1:
        return new[0] - old[0]
    return None


def _measure(current, previous, side, measure, rows):
    weights = _weights(current, side, measure)
    levels = _levels(weights)
    summary = _summary(levels) | dict(observed=len(weights))
    matched, old, new, repriced = [], {}, {}, {}
    if previous:
        prior = _weights(previous, side, measure)
        matched = sorted(weights.keys() & prior.keys())
        old = _levels({k: prior[k] for k in matched})
        new = _levels({k: weights[k] for k in matched})
        comparison = dict(
            matched=len(matched),
            previous_only=len(prior) - len(matched),
            current_only=len(weights) - len(matched),
            oi_changed=sum(current.quotes[k].oi != previous.quotes[k].oi for k in matched),
            previous=_summary(old),
            current=_summary(new),
        )
        comparison["shift_usd"] = _shift(comparison["previous"], comparison["current"])
        if measure == _GAMMA:
            # First revalue the same OI at the latest reported gamma and spot.
            repriced = _levels(
                {
                    k: _dollar_gamma(previous.quotes[k].oi, current.quotes[k].gamma, current.spot)
                    for k in matched
                }
            )
            comparison.update(
                previous_oi_at_current_gamma_and_spot=_summary(repriced),
                revaluation_usd=sum(repriced.values()) - sum(old.values()) if matched else None,
                oi_update_usd=sum(new.values()) - sum(repriced.values()) if matched else None,
            )
        summary["comparison"] = comparison

    observed = Counter(k[2] for k in weights)
    common = Counter(k[2] for k in matched)
    selected = Counter(k[2] for k in current.quotes if k[1] == side)
    for strike in sorted(selected):
        amount = levels.get(strike)
        rows.append(
            dict(
                right=side,
                strike=strike,
                distance_pct=round((strike / current.spot - 1) * 100, 6),
                measure=measure,
                selected=selected[strike],
                observed=observed[strike],
                amount=amount,
                share=round(amount / summary["total"], 10)
                if summary["total"] and amount is not None
                else None,
                matched=common[strike] if previous else None,
                previous_matched=old.get(strike),
                repriced_matched=repriced.get(strike),
                current_matched=new.get(strike),
            )
        )
    return summary


def report(path, previous=None, as_of=None):
    import exchange_calendars as xc

    schedule = xc.get_calendar("XNYS").schedule
    current = _load(path, schedule)
    now = _time(as_of) if as_of is not None else datetime.now(UTC)
    if not 0 <= (now - current.asof).total_seconds() <= _MAX_CAPTURE_AGE:
        raise ValueError("Latest capture is stale or in the future. For replay specify --as-of.")
    prior = _load(previous, schedule) if previous else None
    if prior:
        if prior.asof >= current.asof or prior.asof > current.started:
            raise ValueError("Expected an earlier, non-overlapping capture.")
        for key in prior.quotes.keys() & current.quotes.keys():
            if prior.quotes[key].contract_id != current.quotes[key].contract_id:
                raise ValueError("IBKR ID changed for a common contract.")
    result = dict(
        instrument="SPY",
        mode="replay" if as_of else "snapshot",
        evaluated_at=now.isoformat(),
        current=current.coverage,
        previous=prior.coverage if prior else None,
        notes=_NOTES,
    )
    rows = []
    for side, name in (("C", "calls"), ("P", "puts")):
        result[name] = dict(selected=sum(k[1] == side for k in current.quotes))
        for measure in (_OI, _GAMMA):
            result[name][measure] = _measure(current, prior, side, measure, rows)
    return result, rows


def _walls(summary):
    return ", ".join(str(k) for k in summary["wall_strikes"]) or "n/a"


def _render(result):
    current = result["current"]
    lines = [
        f"SPY  ${current['spot']}  |  {current['asof']}  |  {result['mode']}",
        f"Selected strikes  ${current['strike_min']} to ${current['strike_max']}  "
        f"|  Expiries  {', '.join(current['expiries'])}",
        f"Capture  {current['status']}  |  Missing counterparts  {current['missing_counterparts']}"
        f"  |  Gamma excluded for model spot  {current['gamma_excluded_model_spot']}",
        "",
        "Side   Measure       Used                 Total   Peak share   Wall strikes (USD)",
    ]
    changes = []
    for name in ("calls", "puts"):
        side = result[name]
        for measure, label in ((_OI, "OI"), (_GAMMA, "Gamma")):
            item = side[measure]
            used = f"{item['observed']}/{side['selected']}"
            total = item["total"]
            value = (
                "n/a" if total is None else (f"{total:,}" if measure == _OI else f"${total:,.2f}")
            )
            share = f"{item['peak_share']:.1%}" if item["peak_share"] else "n/a"
            lines.append(
                f"{name.title():6} {label:8} {used:>8} {value:>21} {share:>12}   {_walls(item)}"
            )
            if change := item.get("comparison"):
                path = [_walls(change["previous"]), _walls(change["current"])]
                if measure == _GAMMA:
                    path.insert(1, _walls(change["previous_oi_at_current_gamma_and_spot"]))
                movement = " -> ".join(path) if change["matched"] else "n/a"
                changes.append(
                    f"{name.title():6} {label:8} {change['matched']:>8} {change['oi_changed']:>12}   "
                    f"{movement}"
                )
    lines.append("OI in contracts. Unsigned gamma in USD per 1% SPY move.")
    if prior := result["previous"]:
        lines += [
            "",
            f"Matched listings only  |  Previous SPY  ${prior['spot']}  |  {prior['asof']}",
            "Gamma shows previous -> updated gamma and spot -> updated OI.",
            "Side   Measure   Matched   OI changed   Wall strikes (USD)",
            *changes,
        ]
    return "\n".join([*lines, "", *result["notes"]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="latest CSV with its adjacent .audit.json")
    parser.add_argument("--previous", type=Path, help="earlier CSV for matched comparisons")
    parser.add_argument("--out", required=True, type=Path, help="new report directory")
    parser.add_argument("--as-of", help="replay clock in ISO 8601 with UTC offset (default now)")
    args = parser.parse_args(argv)
    try:
        result, rows = report(args.csv, args.previous, args.as_of)
        summary = _render(result)
        payload = json.dumps(result, indent=2, default=float, allow_nan=False)
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "wall.json").write_text(payload + "\n", encoding="utf-8")
        with (args.out / "strikes.csv").open("x", encoding="ascii", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(summary)
    except (OSError, ValueError) as exc:
        print(f"SPY wall report stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
