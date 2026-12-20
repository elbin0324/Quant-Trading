"""Delayed MES book for preregistered maps. One commitment per disjoint window."""

from datetime import date
from itertools import groupby
from math import isfinite

FEE = 122  # cents. Bid and ask already charge the quoted spread.
TICK_VALUE = 125
START, RESERVE, MAX_RISK, DAILY = 3_000_000, 2_000_000, 12_000, 30_000


def _ticks(price):
    if type(price) not in (float, int) or not isfinite(price) or price <= 0 or price * 4 % 1:
        raise ValueError("Expected positive quarter-point price")
    return int(price * 4)


class Book:
    """Carry capital and the session budget across consecutive windows."""

    def __init__(self, stress=False):
        self.stress = stress
        self.delay = 12 if stress else 6
        self.adverse = int(stress)
        self.days = []
        self._balance = START
        self._row = None

    def start(self, day, start_s, end_s):
        if (
            self._row is not None
            or date.fromisoformat(day).isoformat() != day
            or type(start_s) is not int
            or type(end_s) is not int
            or not 0 <= start_s < end_s < 86400
        ):
            raise ValueError("Expected a new, valid session window")
        prev = self.days[-1] if self.days else None
        if prev and (day, start_s) <= (prev["date"], prev["end_s"]):
            raise ValueError("Overlapping or out-of-order windows")
        if not prev or day != prev["date"]:
            self._today = 0
            self._halt = False
        self._next = start_s
        self._row = dict(
            date=day,
            start_s=start_s,
            end_s=end_s,
            status="idle",
            reason="no_signal",
            signal_s=None,
            side=None,
            kind=None,
            level=None,
            target=None,
            stop=None,
            planned_risk=None,
            entry_s=None,
            entry=None,
            trigger_s=None,
            exit_s=None,
            exit=None,
            gross=None,
            fee=None,
            net=0.0,
        )
        if self._balance is None or self._halt:
            reason = "prior_unresolved" if self._balance is None else "prior_gap"
            self._row.update(status="locked", reason=reason, net=None)

    def _gap(self):
        row = self._row
        if row["status"] == "pending":
            # The order is irrevocable. A missing entry is as serious as a missing exit.
            row.update(status="unresolved", reason="gap", net=None)
            self._balance = None
        elif row["status"] == "idle":
            row.update(status="missing", reason="gap", net=None)
            self._halt = True

    def _submit(self, s, signal, es, spread):
        side = signal["side"]
        if type(side) is not int or side not in (-1, 1) or signal["s"] != s:
            raise ValueError("Signal must match the current quote and specify a side")
        _ticks(signal["level"])
        risk = side * (es - _ticks(signal["stop"]))
        room = side * (_ticks(signal["target"]) - es)
        if min(risk, room) <= 0:
            raise ValueError("Signal must place the current ES price between stop and target")
        row = self._row
        planned = (risk + spread + 2 * self.adverse) * TICK_VALUE + FEE
        row.update({k: signal[k] for k in ("side", "kind", "level", "target", "stop")})
        row.update(signal_s=s, planned_risk=planned / 100)
        if s + 2 * self.delay >= row["end_s"]:
            reason = "too_late"
        elif room * TICK_VALUE <= spread * TICK_VALUE + FEE:
            reason = "room"
        elif planned > MAX_RISK or planned > DAILY + self._today:
            reason = "risk"
        elif self._balance - planned < RESERVE:
            reason = "reserve"
        else:
            row.update(status="pending", reason=None, net=None)
            return
        row.update(status="declined", reason=reason)

    def step(self, quote, signal=None):
        """Process one synchronized ES mark and MES bid/ask, in session-second order."""
        row = self._row
        s = quote["s"]
        if row is None or type(s) is not int or not self._next <= s <= row["end_s"]:
            raise ValueError("Quote outside the next session-second range")
        es, bid, ask = (_ticks(quote[k]) for k in ("es", "bid", "ask"))
        if ask < bid:
            raise ValueError("Crossed MES quote")
        if s != self._next:
            self._gap()
        self._next = s + 1
        if row["status"] == "idle" and signal:
            result = signal.get("status", "signal")
            if result == "signal":
                self._submit(s, signal, es, ask - bid)
            elif result in ("invalidated", "target_reached", "warmup", "room"):
                if signal["s"] != s:
                    raise ValueError("Veto must be known on the current quote")
                row.update(status="declined", reason=result, signal_s=s)
        if row["status"] != "pending":
            return
        side = row["side"]
        entry_s = row["signal_s"] + self.delay
        if s == entry_s:
            self._entry = (ask if side > 0 else bid) + side * self.adverse
            row.update(entry_s=s, entry=self._entry / 4)
        if row["trigger_s"] is None:
            if side * (es - _ticks(row["stop"])) <= 0:
                row.update(reason="stop", trigger_s=s)
            elif side * (es - _ticks(row["target"])) >= 0:
                row.update(reason="target", trigger_s=s)
            elif s == row["end_s"] - self.delay:
                row.update(reason="time", trigger_s=s)
        # A barrier in transit cannot cancel the order. Flatten after the entry
        # is received, paying the same latency as every other market exit.
        if row["trigger_s"] is None or s < max(entry_s, row["trigger_s"]) + self.delay:
            return
        exit_ticks = (bid if side > 0 else ask) - side * self.adverse
        gross = side * (exit_ticks - self._entry) * TICK_VALUE
        self._balance += gross - FEE
        self._today += gross - FEE
        row.update(
            status="settled",
            exit_s=s,
            exit=exit_ticks / 4,
            gross=gross / 100,
            fee=FEE / 100,
            net=(gross - FEE) / 100,
        )

    def finish(self):
        if self._row is None:
            raise ValueError("No current window")
        row = self._row
        if self._next <= row["end_s"]:
            self._gap()
        if row["status"] == "pending":
            raise RuntimeError("Order still pending after the forced exit")
        row.update(
            complete=row["net"] is not None,
            balance=None if self._balance is None else self._balance / 100,
        )
        self.days.append(row)
        self._row = None
        return row


def _total(rows, field):
    values = [r[field] for r in rows]
    return None if None in values else round(sum(values), 2)


def _delta(p, e):
    return None if p is None or e is None else round(e - p, 2)


def _entry(row):
    return (row["entry_s"], row["side"]) if row["status"] == "settled" else None


def paired(price, exposure):
    """Compare exposure minus price. A missing window invalidates the whole date."""
    if (
        not price.days
        or price.stress != exposure.stress
        or price._row is not None
        or exposure._row is not None
    ):
        raise ValueError("Expected two completed books under the same cost scenario")
    windows = []
    for p, e in zip(price.days, exposure.days, strict=True):
        key = {k: p[k] for k in ("date", "start_s", "end_s")}
        if any(e[k] != v for k, v in key.items()):
            raise ValueError("Both maps must use the same calendar and windows")
        windows.append(dict(**key, price=p, exposure=e, delta=_delta(p["net"], e["net"])))
    daily = []
    for day, group in groupby(windows, key=lambda r: r["date"]):
        rows = list(group)
        p = _total([r["price"] for r in rows], "net")
        e = _total([r["exposure"] for r in rows], "net")
        daily.append(
            dict(
                date=day,
                price_net=p,
                exposure_net=e,
                delta=_delta(p, e),
                price_trades=None
                if p is None
                else sum(_entry(r["price"]) is not None for r in rows),
                exposure_trades=None
                if e is None
                else sum(_entry(r["exposure"]) is not None for r in rows),
                changed_entries=(
                    None
                    if p is None or e is None
                    else sum(_entry(r["price"]) != _entry(r["exposure"]) for r in rows)
                ),
            )
        )
    matched = [r for r in daily if r["delta"] is not None]
    delta = _total(daily, "delta")
    return dict(
        stress=price.stress,
        complete=delta is not None,
        n=len(daily),
        known=len(matched),
        price_net=_total(daily, "price_net") if delta is not None else None,
        exposure_net=_total(daily, "exposure_net") if delta is not None else None,
        delta=delta,
        per_day=None if delta is None else delta / len(daily),
        known_delta=_total(matched, "delta") if matched else None,
        known_days_with_entry_change=sum(r["changed_entries"] > 0 for r in matched),
        daily=daily,
        windows=windows,
    )
