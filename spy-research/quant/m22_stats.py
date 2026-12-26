"""V22. Test the fixed 30-minute book against four prespecified benchmarks."""

from . import m21_stats as shared
from .m21_account import COST, DELAYS, MATCHED

PRIMARY = "full_dynamic"
SHORT = "short_dynamic"
CONTROLS = ("cash", "base_dynamic", SHORT, "full_static")


def _accounts(days, daily):
    reports, cash, fixed = shared._account_series(days, daily)
    # The accounting engine also outputs the unconditional trailing route.
    # With deterministic management these are two labels for one policy.
    keys = ["scenario", "date"]
    fields = ["net_cents", "n"]

    def subset(name):
        return daily.loc[daily.policy.eq(name)].set_index(keys)[fields].sort_index()

    if not subset(PRIMARY).equals(subset("full_trail")):
        raise ValueError("Deterministic exits differ from the unconditional trailing book")
    del reports["full_trail"]
    return reports, cash, fixed


def _portfolios(days, daily, short_daily):
    books, cash, fixed = _accounts(days, daily)
    short_books, short_cash, _ = _accounts(days, short_daily)
    books[SHORT] = short_books[PRIMARY]
    contrasts = {}
    for control in CONTROLS:
        for delay in DELAYS:
            left = cash[PRIMARY, delay]
            if control == "cash":
                delta = left
            elif control == SHORT:
                delta = shared._difference(left, short_cash[PRIMARY, delay])
            else:
                delta = shared._difference(left, cash[control, delay])
            contrasts[control, delay] = delta
    return dict(
        books=books,
        primary=dict(challenger=PRIMARY, **shared._comparisons(days, contrasts)),
        matched=dict(repriced=MATCHED, **shared._comparisons(days, fixed)),
    )


def _diagnostics(days, events, paths, scores):
    a = shared._decisions(days, events, paths, scores)
    labels = []
    for delay, code in ((6, "n"), (12, "z")):
        panel = a.copy()
        for side, name in ((1, "long"), (-1, "short")):
            cols = [*shared.ID, "touch_s", "trail_gross", "trail_net", "static_net"]
            use = paths.loc[paths.side.eq(side) & paths.delay.eq(delay), cols]
            aligned = a[shared.ID].merge(use, on=shared.ID, sort=False, validate="1:1")
            if len(a) != len(aligned):
                raise ValueError("Missing side or delayed exit")
            for field in ("trail_gross", "trail_net", "static_net"):
                aligned[field] = shared._integer(aligned[field]).astype(float)
            active = aligned.touch_s.notna()
            available = aligned.touch_s + delay < aligned.s + 1800
            if (
                not a[f"{code}_{name}_trail"].eq(1).all()
                or (active & ((aligned.touch_s <= aligned.s + delay) | ~available)).any()
                or not aligned.static_net[~active].equals(aligned.trail_net[~active])
                or not aligned.trail_net.equals(aligned.trail_gross - COST[delay])
            ):
                raise ValueError("Expected deterministic trailing after an actionable +1R touch")
            panel[name + "_gross"] = aligned.trail_gross / 100
        labels.append(shared._entry_report(panel))
    # The second comparison reuses forecasts made on the six-second training target.
    return dict(entry=labels[0], delayed_entry=labels[1])


def stats(days, daily, events, paths, scores, short_daily):
    """Summarize the registered account family and the price-based forecast diagnostics."""
    days = shared._validate_days(days)
    return dict(
        scope=(
            "Exploratory 30-minute ES price proxies on reused dates. "
            "Short control refits the same design on ten-minute trailing outcomes. "
            "No adjustment for prior searches or dependence between months."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        months=len({d[:7] for d in days}),
        seed=shared.SEED,
        draws=shared.DRAWS,
        **_portfolios(days, daily, short_daily),
        **_diagnostics(days, events, paths, scores),
    )
