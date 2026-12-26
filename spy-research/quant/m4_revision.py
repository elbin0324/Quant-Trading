"""One development revision. See docs/m4-revision.md."""

from .m2_sim import COST
from .m4_market import CASH, END


def add(frame):
    """Apply the same frozen entry test without reading any realized outcome."""
    valid = (
        (frame.s >= CASH)
        & (frame.s < END)
        & frame.family.isin(["break", "retest"])
        & (frame.plan == "clock")
    )
    return frame.assign(revision=frame.raw.where(valid & (frame.raw > COST), 0.0))
