"""Separate Python reconstruction of the integrated single-stop account.

No native engine imports. Market prices are integer 1/1,000,000 USD units.
Cash, fees and marks are integer cents. Prices rounded only at settlement.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from math import ceil, floor
from pathlib import Path

import numpy as np
import pandas as pd

USD = 1_000_000
CENT = 10_000


@dataclass(frozen=True)
class Terms:
    delay: int = 2
    slip: int = 1
    risk: int = 7_500
    daily: int = 22_500
    hold: int = 90
    cash: int = 3_000_000
    floor: int = 2_500_000
    gross_limit: float = 1.0
    compound: bool = False
    participation: float = 0.0
    maintenance: float = 0.0
    stop_slip: int = 0

    def day_limit(self, opening):
        return half_up(self.daily * opening / self.cash) if self.compound else self.daily


def tape(path, end=2021):
    with np.load(path, allow_pickle=False) as f:
        n = np.searchsorted(f["dates"], (end + 1) * 10000)
        data = {k: f[k][:n].copy() for k in f.files}
    if not np.all(np.diff(data["dates"]) > 0):
        raise ValueError("Dates must increase")
    return data


def grid_prices(data):
    x = data["bars"][:, :, :4] * USD
    p = np.rint(x).astype("int64")
    np.testing.assert_allclose(x, p, rtol=0, atol=1e-7)
    return p


def risk_grid(data):
    """Independent rolling estimates using explicit preceding slices and convolutions."""
    bars, valid = data["bars"], data["valid"]
    times = np.arange(14, 380, 5)
    shape = (len(valid), len(times))
    ready, risk = np.zeros(shape, bool), np.empty(shape)
    c = bars[:, :, 3]
    r = np.abs(np.log(c / np.column_stack((bars[:, 0, 0], c[:, :-1]))))
    usable = valid.copy()
    usable[:, 1:] &= valid[:, :-1]
    source = np.where(usable, r.clip(max=0.005), 0.0)
    weight = np.sqrt(np.pi / 2)
    smooth = np.convolve(np.ones(390), np.ones(5), "same")
    for i in range(len(valid)):
        history = slice(max(0, i - 40), i)
        if valid[history].all(1).sum() >= 20:
            ready[i] = np.logical_and.accumulate(valid[i])[times]
        s = weight * (source[history].sum(0) + 0.00030) / (1 + usable[history].sum(0))
        filtered = np.convolve(s, np.ones(5), "same") / smooth
        filtered[-2:] = s[-2:]
        sig = filtered.clip(0.00007, 0.01)
        magnitude = np.minimum(6.0, weight * r[i] / sig)
        elapsed = magnitude.cumsum()[times] / (times + 1)
        local = np.convolve(magnitude, np.ones(30), "full")[times] / np.minimum(times + 1, 30)
        ad = np.clip(0.30 + 0.45 * local + 0.25 * elapsed, 0.5, 4.0)
        forecast_ss = np.convolve(sig**2, np.ones(30), "full")[times + 31]
        sd = np.sqrt(forecast_ss * 30 / np.minimum(30, 388 - times))
        risk[i] = c[i, times] * np.maximum(0.001, 1.4 * sd * ad)
    return times, ready, risk


def half_up(n):
    return floor(n + 0.50000001)


def cash_change(price_delta, qty):
    """Price delta is in 1/1,000,000 dollars. Round to cents, ties away from zero."""
    return (1 if price_delta >= 0 else -1) * ((abs(price_delta) * qty + CENT // 2) // CENT)


def fee(q, p, sale):
    """Combined fixed and regulatory ticket, cents. p in 1/1,000,000 USD."""
    commission = min(q * p / USD, max(100, q / 2))
    regulatory = 0.0003 * q
    if sale:
        regulatory += 0.02 * q + q * p * 0.00206 / USD
    return half_up(commission + regulatory)


def size(cash, today, spot, risk, cfg, liquidity=10_000_000):
    """Choose largest whole-share count with room for commission and reserve."""
    limit = half_up(cfg.risk * cash / cfg.cash) if cfg.compound else cfg.risk
    budget = min(limit, cfg.day_limit(cash - today) + min(today, 0), cash - cfg.floor)
    cap_price = spot * 1.005 + CENT * cfg.slip
    risk_cents = 100 * risk + 1 + cfg.stop_slip
    cap = floor(min(cash * cfg.gross_limit * CENT / cap_price, budget / risk_cents, liquidity))
    for q in range(cap, 0, -1):
        opening = q * cap_price / CENT + fee(q, cap_price, True)
        if opening > cash * cfg.gross_limit + 1e-6:
            continue
        # With one long or short entry and a single sale, fees are symmetric.
        tickets = fee(q, cap_price + CENT * cfg.slip, False) + fee(
            q, cap_price - CENT * cfg.slip, True
        )
        reserve = half_up(q * (risk_cents + 2 * cfg.slip)) + tickets
        if reserve <= budget:
            return q, reserve
    return 0, 0


def hurdle(spot, risk):
    cfg = Terms()
    q, _ = size(cfg.cash, 0, spot, risk, cfg)
    if not q:
        return np.inf
    return (fee(q, spot + CENT, False) + fee(q, spot - CENT, True) + 2 * q) / (100 * q)


def check_proposals(data, prices, orders):
    times, ready, risk = risk_grid(data)
    d, t = orders.day.values, orders.t.values
    j = np.searchsorted(times, t)
    assert (t <= 359).all() and (times[j] == t).all()
    assert ready[d, j].all() and np.all(np.diff(390 * d + t) > 0)
    assert (orders.hold == 90).all() and (orders.parts == 1).all()
    assert not (orders["first"].any() or orders.trail.any())
    assert (orders.side.abs() == 1).all()
    actual = risk[d, j]
    np.testing.assert_allclose(orders.risk, actual, rtol=1e-9, atol=1e-10)
    np.testing.assert_allclose(orders.spot * USD, prices[d, t, 3], rtol=0, atol=1e-6)
    cost = [hurdle(int(s), r) for s, r in zip(prices[d, t, 3], actual)]
    np.testing.assert_allclose(orders.cost_est, cost, rtol=1e-9, atol=1e-10)
    np.testing.assert_allclose(orders.forecast - orders.cost_est, orders.expected_net, atol=1e-9)
    np.testing.assert_allclose(orders.forecast, orders.forecast_90, atol=1e-9)
    assert (orders.forecast > cost).all()
    return orders.assign(risk=actual)


def path(prices, good, side, begin, risk, hold, exit_signal=None, delay=2):
    """Precompute reference exit and liquidation marks without knowing size or cash."""
    entry = int(prices[begin, 0])
    boundary = entry / CENT - side * 100 * risk
    stop = CENT * (floor(boundary + 1e-8) if side > 0 else ceil(boundary - 1e-8))
    deadline = min(begin + hold, 389)
    marks, wick_count, gap = [], 0, -1
    pending = -1
    for end in range(begin, deadline + 1):
        op, hi, lo, close = map(int, prices[end])
        if not good[end]:
            gap = end
            end = end + int(np.flatnonzero(good[end:])[0])
            ref, reason = int(prices[end, 0]), "gap"
            break
        if end == deadline:
            ref, reason = op, ("timeout" if deadline == begin + hold else "cutoff")
            break
        if (op - stop) * side <= 0:
            ref, reason = op, "stop"
            break
        if end == pending:
            ref, reason = op, "signal"
            break
        marks.append(op)
        wick_count += hi * 100 > max(op, close) * 101 or lo * 100 < min(op, close) * 99
        if lo <= stop <= hi:
            ref, reason = stop, "stop"
            break
        marks.append(close)
        if pending < 0 and exit_signal is not None and exit_signal[end]:
            pending = end + delay
    marks.append(ref)
    return entry, deadline, stop, gap, end, reason, ref, marks, wick_count


def replay(data, prices, orders, cfg, start, controls=None):
    """Replay sorted proposals. Publish rows only for comparison in memory."""
    decisions, fills, sessions = [], [], []
    cash = peak = cfg.cash
    drawdown = 0
    floor_hit = margin_hit = False
    by_day = {day: rows for day, rows in orders.groupby("day", sort=True)}
    dates, valid = data["dates"], data["valid"]
    for d in np.flatnonzero(dates >= start * 10000):
        date = int(dates[d])
        loss_limit = cfg.day_limit(cash)
        free, today, daily_hit = -1, 0, False
        tally = Counter()
        for row in by_day[d].itertuples() if d in by_day else ():
            t, side = row.t, row.side
            identity = dict(day=d, date=date, order_id=row.Index)
            decision = dict(
                **identity,
                t=t,
                side=side,
                risk=row.risk,
                hold=cfg.hold,
                status="busy",
                reason="none",
            )
            decisions.append(decision)
            if t < free:
                continue
            decision.update(cash_before=cash / 100, day_before=today / 100)
            if floor_hit or margin_hit or daily_hit:
                decision.update(status="floor" if floor_hit or margin_hit else "daily_halt")
                continue
            assert valid[d, : t + 1].all()
            liquidity = 10_000_000
            if cfg.participation:
                volume = data["bars"][d, max(0, t - 4) : t + 1, 4].mean()
                liquidity = floor(cfg.participation * volume + 1e-8)
            q, reserve = size(cash, today, int(prices[d, t, 3]), row.risk, cfg, liquidity)
            if not q:
                decision.update(status="unfunded")
                continue
            begin = t + cfg.delay
            decision.update(
                qty=q, reserve=reserve / 100, entry_t=begin, deadline=min(begin + cfg.hold, 389)
            )
            if not valid[d, t + 1 : begin + 1].all():
                free = t + 1 + int((~valid[d, t + 1 : begin + 1]).argmax())
                decision.update(status="cancel_gap")
                continue
            entry = int(prices[d, begin, 0])
            paid = entry + side * CENT * cfg.slip
            opening = fee(q, paid, side < 0)
            if q * paid + CENT * opening > CENT * cash * cfg.gross_limit + 0.01:
                free = begin
                decision.update(status="excess_gross")
                continue
            name = "exit_long" if side > 0 else "exit_short"
            signal = controls[name][d] if controls and name in controls else None
            _, deadline, stop, gap, free, reason, ref, marks, wicks = path(
                prices[d], valid[d], side, begin, row.risk, cfg.hold, signal, cfg.delay
            )
            exit_slip = cfg.slip + (cfg.stop_slip if reason in ("stop", "gap") else 0)
            exit_price = ref - side * CENT * exit_slip
            closing = fee(q, exit_price, side > 0)
            friction = q * cfg.slip
            gross = cash_change((ref - entry) * side, q)
            net = gross - friction - q * exit_slip - opening - closing
            if cfg.maintenance:
                # A standing stop takes priority over any later adverse
                # extreme in its bar. For all surviving bars test extremes.
                holding = prices[d, begin : (free if gap < 0 else gap), 2 if side > 0 else 1]
                worst = min([entry, ref, *holding], key=lambda p: side * p)
                worst = int(worst)
                value = cash + cash_change((worst - entry) * side, q) - opening - 2 * friction
                value -= fee(q, worst - side * CENT * cfg.slip, side > 0)
                margin_hit = value + 1.0e-6 < cfg.maintenance * q * worst / CENT
                decision.update(margin_hit=int(margin_hit))
            low = high = excursion = 0
            for mark in marks[:-1] + [None]:
                if mark is not None:
                    liquidate = fee(q, mark - side * CENT * cfg.slip, side > 0)
                    value = (
                        cash_change((mark - entry) * side, q) - opening - liquidate - 2 * friction
                    )
                else:
                    value = net
                low, high = min(low, value), max(high, value)
                excursion = max(excursion, high - value)
                peak = max(peak, cash + value)
                drawdown = max(drawdown, peak - cash - value)
                if cash + value <= cfg.floor:
                    floor_hit = True
                if today + value <= -loss_limit:
                    daily_hit = True
            assert value == net
            for leg, minute, sign, reference, charge, earned, why in (
                (0, begin, side, entry, opening, 0, "entry"),
                (1, free, -side, ref, closing, gross, reason),
            ):
                slip = exit_slip if leg else cfg.slip
                fills.append(
                    dict(
                        **identity,
                        leg=leg,
                        minute=minute,
                        side=sign,
                        reference=reference / USD,
                        price=reference / USD + sign * slip / 100,
                        reason=why,
                        qty=q,
                        gross=earned / 100,
                        friction=q * slip / 100,
                        fees=charge / 100,
                        net=(earned - charge - q * slip) / 100,
                        stop=stop / USD,
                    )
                )
            today += net
            cash += net
            decision.update(
                status="filled",
                entry=entry / USD,
                exit_t=free,
                reason=reason,
                gross=gross / 100,
                friction=(friction + q * exit_slip) / 100,
                fees=(opening + closing) / 100,
                net=net / 100,
                equity=cash / 100,
                initial_stop=stop / USD,
                final_stop=stop / USD,
                amendments=0,
                ambiguous=0,
                wicks=wicks,
                min_mark=low / 100,
                max_mark=high / 100,
                mark_dd=excursion / 100,
                exits=1,
                floor_hit=int(floor_hit),
                daily_hit=int(daily_hit),
                gap_t=gap,
                over_risk=int(-net > reserve),
            )
            tally.update(
                trades=1,
                gross=gross,
                fees=opening + closing,
                friction=friction + q * exit_slip,
                wicks=wicks,
                over_risk=int(-net > reserve),
            )
        sessions.append(
            dict(
                day=d,
                date=date,
                trades=tally["trades"],
                gross=tally["gross"] / 100,
                friction=tally["friction"] / 100,
                fees=tally["fees"] / 100,
                net=today / 100,
                wicks=tally["wicks"],
                ambiguous=0,
                over_risk=tally["over_risk"],
                equity=cash / 100,
                marked_drawdown=drawdown / 100,
            )
        )
    decisions = pd.DataFrame(decisions)
    trades = decisions.loc[decisions.status.eq("filled")].reset_index(drop=True)
    return dict(
        decisions=decisions, trades=trades, fills=pd.DataFrame(fills), daily=pd.DataFrame(sessions)
    )


def compare(book, root):
    for k, df in book.items():
        source = root / (k + (".csv" if k == "daily" else ".csv.gz"))
        actual = pd.read_csv(source)
        pd.testing.assert_frame_equal(
            actual[df.columns], df, check_dtype=False, check_exact=False, rtol=0, atol=1e-8, obj=k
        )
    x = book["daily"]
    t = book["trades"]
    return dict(
        results="matched",
        days=len(x),
        decisions=len(book["decisions"]),
        dispositions={k: int(v) for k, v in book["decisions"].status.value_counts().items()},
        trades=len(t),
        fills=len(book["fills"]),
        gross=round(x.gross.sum(), 2),
        fees=round(x.fees.sum(), 2),
        friction=round(x.friction.sum(), 2),
        net=round(x.net.sum(), 2),
        ending=float(x.equity.iloc[-1]),
        marked_dd=float(x.marked_drawdown.max()),
        risk_overshoots=int(x.over_risk.sum()),
        gaps=int((t.gap_t >= 0).sum()),
        exits={k: int(v) for k, v in t.reason.value_counts().items()},
    )


def audit(source, results, start=2015, end=2021):
    data = tape(source, end)
    prices = grid_prices(data)
    proposed = pd.read_csv(results / "proposals.csv.gz")
    assert (data["dates"][proposed.day] >= start * 10000).all()
    orders = check_proposals(data, prices, proposed)
    out = dict(
        first=int(data["dates"][np.searchsorted(data["dates"], start * 10000)]),
        last=int(data["dates"][-1]),
        proposals=len(orders),
        max_risk_error=float(np.abs(proposed.risk - orders.risk).max()),
        accounts={},
    )
    for name, risk, daily, hold in [
        ("base", 7500, 22500, 90),
        ("larger", 15000, 30000, 90),
        ("base_hold180", 7500, 22500, 180),
        ("larger_hold180", 15000, 30000, 180),
    ]:
        for tag, delay, slip in [("normal", 2, 1), ("stress", 3, 2)]:
            folder = results / name / tag
            if not (folder / "decisions.csv.gz").is_file():
                if name == "base":
                    raise FileNotFoundError(folder)
                continue
            cfg = Terms(delay, slip, risk, daily, hold)
            report = compare(replay(data, prices, orders, cfg, start), folder)
            out["accounts"][name + "_" + tag] = report
            print(name, tag, report, flush=True)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tape", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--start", type=int, default=2015)
    p.add_argument("--end", type=int, default=2021)
    args = p.parse_args()
    result = audit(args.tape, args.results, args.start, args.end)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
