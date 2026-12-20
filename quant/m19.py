"""Shared units for offline V19 ES Last / MES bid and ask research."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Frame:
    """Last fresh observations strictly before boundary s. Prices are quarter ticks."""

    s: int
    es: int | None = None
    volume: int = 0
    bid: int | None = None
    ask: int | None = None
    bid_size: int = 0
    ask_size: int = 0


@dataclass(frozen=True, slots=True)
class Watch:
    day: str
    s: int
    d: int
    pivot: int
    b: int


@dataclass(frozen=True, slots=True)
class Signal:
    status: str
    adverse_s: int | None = None
    decision_s: int | None = None
    stop: int | None = None
    confirmed: bool = False


def _coverage(frames):
    """Observed span and missing observations. Neither clock implies venue completeness."""
    n = len(frames)
    es = sum(f.es is not None for f in frames)
    mes = sum(f.bid is not None and f.ask is not None for f in frames)
    paired = sum(f.es is not None and f.bid is not None and f.ask is not None for f in frames)
    run = best = 0
    for f in frames:
        if f.es is not None and f.bid is not None and f.ask is not None:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return dict(
        first_s=frames[0].s if n else None,
        last_s=frames[-1].s if n else None,
        observed_span=n,
        es=es,
        mes=mes,
        paired=paired,
        missing_es=n - es,
        missing_mes=n - mes,
        longest_paired_run=best,
    )


def _compare(control, challenger):
    """Attribute booked differences on identical windows, with quote gaps left unknown."""
    complete = control["complete"] and challenger["complete"]
    skipped_losses = skipped_wins = common = restored = displaced = joint = 0
    for a, b in zip(control["ledger"], challenger["ledger"], strict=True):
        if any(
            a[k] != b[k]
            for k in ("day", "s", "d", "pivot", "b", "signal", "confirmed", "decision_s")
        ):
            raise ValueError("Different opportunities used for the two arms")
        x, y = a["fill"], b["fill"]
        if x and y:
            if x != y:
                raise ArithmeticError("Shared orders must receive the same execution")
            common += 1
        elif x and x["net"] is not None:
            if b["status"] == "unconfirmed":
                if b["funding_status"] == "allowed":
                    skipped_losses += max(0, -x["net"])
                    skipped_wins += max(0, x["net"])
                elif b["funding_status"] in ("floor", "loss_budget"):
                    joint += x["net"]
                else:
                    raise ArithmeticError("Missing financial eligibility for a rejected recovery")
            else:
                displaced += x["net"]
        elif y and y["net"] is not None:
            restored += y["net"]
    if not complete:
        return dict(known=False, delta=None, reason="Unresolved exposure in at least one account")
    change = challenger["net"] - control["net"]
    if change != skipped_losses - skipped_wins + restored - displaced - joint:
        raise ArithmeticError("Unexplained booked difference")
    return dict(
        known=True,
        delta=change,
        shared=common,
        avoided_losses=skipped_losses,
        missed_gains=skipped_wins,
        joint_control_only=joint,
        other_control_only=displaced,
        other_challenger_only=restored,
    )


def study(sessions, *, synthetic=False):
    """Offline event-driven comparison. Every contact is retained in both ledgers."""
    from collections import Counter
    from dataclasses import asdict

    from .m19_account import replay
    from .m19_context import describe
    from .m19_signal import decide
    from .m19_stream import watches

    if not sessions or not any(sessions.values()):
        raise ValueError("No completed session seconds.")
    coverage = {}
    events = []
    observations = []
    for day, frames in sorted(sessions.items()):
        coverage[day] = _coverage(frames)
        for watch in sorted(watches(day, frames), key=lambda w: (w.s, w.d)) if frames else ():
            signal = decide(watch, frames)
            events.append((watch, signal))
            observations.append(
                dict(
                    watch=asdict(watch),
                    signal=asdict(signal),
                    context=describe(watch, signal, frames),
                )
            )
    outcomes = {}
    for delay in (6, 12):
        control, challenger = (
            replay(sessions, events, confirmed=q, delay=delay) for q in (False, True)
        )
        outcomes[str(delay)] = dict(
            control=control, challenger=challenger, comparison=_compare(control, challenger)
        )
    return dict(
        evidence="Synthetic mechanics only"
        if synthetic
        else "Offline capture, provenance unverified",
        units=dict(
            money="USD cents",
            price="quarter-point ticks",
            clock="seconds after prior 18:00 Eastern",
        ),
        eligibility="Research only. Partial captures cannot establish trading frequency or profitability.",
        calendar_verified=False,
        coverage=coverage,
        counts=dict(Counter(q.status for _, q in events)),
        events=observations,
        results=outcomes,
    )
