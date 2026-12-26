"""Offline audit of the observations underlying V19, with explicitly declared dates."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Packet:
    """One ES Last or MES BidAsk observation. Price fields are quarter ticks."""

    s: int
    us: int
    age: int
    symbol: str
    price: int
    size: int
    ask: int | None = None
    ask_size: int | None = None

    @property
    def fresh(self) -> bool:
        return 0 <= self.age <= 2

    @property
    def received_us(self) -> int:
        return (self.s - 1) * 1_000_000 + self.us


def run(sources, start: str, end: str, synthetic: bool = False):
    """Retain V19's conditional ledger and check it against the full packet record."""
    from collections import defaultdict

    from .m19 import study
    from .m20_calendar import load
    from .m20_economics import analyze
    from .m20_execution import audit
    from .m20_journal import journal

    sessions, packets, coverage = load(sources, start, end)
    book = study(sessions, synthetic=synthetic)
    grouped = defaultdict(list)
    for event in book["events"]:
        grouped[event["watch"]["day"]].append(event)
    rows = []
    for day, frames in sessions.items():
        info = coverage["days"][day]
        for key in (
            "first_s",
            "last_s",
            "observed_span",
            "es",
            "mes",
            "paired",
            "longest_paired_run",
        ):
            if info[key] != book["coverage"][day][key]:
                raise ArithmeticError(f"{day} coverage mismatch for {key}")
        rows.extend(journal(day, frames, packets[day], grouped[day], segments=info["segments"]))
    for result in book["results"].values():
        for arm in ("control", "challenger"):
            for event, row, order in zip(book["events"], rows, result[arm]["ledger"], strict=True):
                if any(
                    row[k] != order[k] or row[k] != event["watch"][k] for k in ("day", "s", "d")
                ):
                    raise ArithmeticError("Lost contact alignment")
                if row["reserved"] != (order["status"] != "overlap"):
                    raise ArithmeticError("Reservation mismatch")
    return dict(
        evidence=book["evidence"],
        live_eligible=False,
        interpretation=(
            "Conditional on observed packets and sampled marks. Missing sessions have unknown activity. "
            "Neither cash nor trade frequency is certified for the declared window."
        ),
        coverage=coverage,
        baseline=book,
        journal=rows,
        execution=audit(book, packets, coverage=coverage),
        economics=analyze(book, sessions),
    )
