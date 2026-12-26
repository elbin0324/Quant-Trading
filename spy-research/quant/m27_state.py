"""Translate simultaneous sweep, response and fill clocks into causal policy inputs."""

import numpy as np
import pandas as pd

from .m27_context import FEATURES, INPUT

STATE = ["date", "s", "delay", "side"]
PORTFOLIO = ["m_elapsed", "m_fill_slip", "m_adverse", "m_efficiency", "m_gain", "m_recent"]
PREFIX = [*FEATURES, "response"]
REVIEW = [*PREFIX, *PORTFOLIO]


def requests(events, paths):
    """A review key is invisible to the entry actor even if the trade eventually wins."""
    cols = ["date", *INPUT, "phase"]
    key = ["date", "s"]
    flat = events[cols].assign(delay=0, side=0, at=events.s)
    live = paths.loc[paths.touch_s.notna(), [*STATE, "touch_s", *PORTFOLIO]].merge(
        events[cols], on=key, how="left", validate="m:1"
    )
    live["at"] = live.pop("touch_s").astype("int64")
    if not live["at"].between(live.s + live.delay + 1, live.s + 1799).all():
        raise ValueError("Review outside exposure")
    if not np.isfinite(live[PORTFOLIO].to_numpy(float)).all() or (live.m_elapsed <= 0).any():
        raise ValueError("Invalid review prefix")
    live["m_elapsed"] = np.log2(1 + live.m_elapsed / 60)
    live[PORTFOLIO] = live[PORTFOLIO].clip(-4, 4)
    rows = pd.concat([flat, live], ignore_index=True).sort_values(STATE, ignore_index=True)
    if rows.duplicated(STATE).any() or not rows.phase.isin(["sweep", "response"]).all():
        raise ValueError("Ambiguous state")
    return rows


def assemble(req, market):
    """Allowlist facts available at each state. In particular exclude settlement fields."""
    if not req.index.equals(market.index):
        raise ValueError("Market states out of order")
    frame = req[[*STATE, "at", *PORTFOLIO]].copy()
    frame[list(FEATURES)] = market[list(FEATURES)]
    frame["response"] = req.phase.eq("response").astype(float)
    return frame[[*STATE, "at", *REVIEW]]


def pack(req, frame):
    """Validate portable inputs and expose the state tuples consumed by the common actor."""
    if not frame.columns.is_unique or list(frame) != [*STATE, "at", *REVIEW]:
        raise ValueError("Unexpected policy feature")
    if not frame[[*STATE, "at"]].equals(req[[*STATE, "at"]]) or frame.duplicated(STATE).any():
        raise ValueError("State keys or timing disagree")
    if not np.array_equal(frame.response.to_numpy(), req.phase.eq("response").to_numpy(float)):
        raise ValueError("Response evidence changed")
    if not np.array_equal(frame[PORTFOLIO].to_numpy(), req[PORTFOLIO].to_numpy(), equal_nan=True):
        raise ValueError("Review data differs from observed prefix")
    active = frame.delay.ne(0)
    if (
        not frame.loc[~active, PORTFOLIO].isna().all().all()
        or not np.isfinite(frame[PREFIX]).all().all()
    ):
        raise ValueError("Invalid market or flat state")
    return {
        tuple(row[:4]): tuple(row[5:] if row[2] else row[5 : 5 + len(PREFIX)])
        for row in frame.itertuples(index=False, name=None)
    }
