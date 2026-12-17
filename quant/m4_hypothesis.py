"""Fixed opening-drive pullback benchmark. See docs/m4-hypothesis.md."""

import numpy as np

from .m4_market import CASH, END

VERSION = "opening-drive-pullback-1"


def score(panel):
    """Return one binary eligibility flag per plan, in input order. No USD forecast."""
    # Opening return and distance from the prior mode already include the
    # proposed side. The mode is inside the prior cash value area, so the sign
    # tells us which boundary we cleared when inside_value is false.
    s = panel["s"].to_numpy(float)
    opening = panel["x_market_opening_rel"].to_numpy(float)
    distance = panel["x_market_value_distance"].to_numpy(float)
    strength = panel["x_strength"].to_numpy(float)
    return (
        (panel["family"].to_numpy() == "reject")
        & (panel["plan"].to_numpy() == "clock")
        & np.isfinite(strength)
        & (strength >= 4)
        & (s >= CASH + 1800)
        & (s < END - 3600)
        & (panel["x_market_opening_seen"].to_numpy() == 1)
        & (opening >= 0.5)
        & (opening <= 1)
        & (panel["x_market_prior_daily_available"].to_numpy() == 1)
        & (panel["x_market_inside_value"].to_numpy() == 0)
        & np.isfinite(distance)
        & (distance > 0)
    ).astype(float)
