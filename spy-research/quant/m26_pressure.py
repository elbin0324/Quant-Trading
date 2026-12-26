"""Prior NQ classified volume, ES price agreement and the later two-hour ES move."""

from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from .m21_paths import FEES
from .m25_pressure import ID, _endpoints, _ic, _months

SEED = 26026
COUNTS = ["nq_volume", "nq_buy", "nq_sell", "nq_delta", "nq_minutes", "nq_estimated"]


def _london_hour(day):
    """08:00 London in Eastern wall time, without asserting an exchange opened."""
    stamp = datetime.fromisoformat(day).replace(hour=8, tzinfo=ZoneInfo("Europe/London"))
    return stamp.astimezone(ZoneInfo("America/New_York")).hour


def _panel(events, paths):
    marks = ["prev_mark", "open_mark", "mark", "r"]
    frame = _endpoints(
        events[[*ID, *marks, *COUNTS, "d", "open_side"]], paths, when=27000, horizon=7200
    )
    a = frame[[*marks, *COUNTS]].to_numpy(float)
    classified = frame.nq_buy + frame.nq_sell
    if (
        not np.isfinite(a).all()
        or (a % 1).any()
        or not frame[marks].gt(0).all().all()
        or not frame.r.ge(12).all()
        or not frame.nq_minutes.eq(60).all()
        or not frame.nq_estimated.eq(0).all()
        or not frame[["nq_buy", "nq_sell"]].ge(0).all().all()
        or not classified.gt(0).all()
        or not classified.le(frame.nq_volume).all()
        or not frame.nq_delta.eq(frame.nq_buy - frame.nq_sell).all()
        or not frame.d.eq(frame.nq_delta.lt(0)).all()
        or not frame.open_side.eq(frame.prev_mark.lt(frame.open_mark)).all()
    ):
        raise ValueError("Unexpected volume source, classification, or previous ES decision")
    frame["residual"] = frame.nq_volume - classified
    # The implementation buys on a strictly negative delta. Unclassified
    # volume assigned wholly to either side gives exact bounds for that test.
    frame["ambiguous"] = (frame.nq_delta - frame.residual < 0) & (
        frame.nq_delta + frame.residual >= 0
    )
    frame["pressure"] = -frame.nq_delta / frame.nq_volume
    frame["price_drop"] = (frame.open_mark - frame.prev_mark) / frame.open_mark
    frame["response"] = (frame.endpoint - frame.mark) / frame.mark
    frame["london_et"] = frame.date.map(_london_hour)
    return frame


def _bp(frame):
    return float(frame.response.mean() * 1e4) if len(frame) else None


def _summary(frame):
    candidate = frame.loc[frame.d.eq(1)]
    paired = frame.loc[frame.response.notna()]
    sell = paired.loc[paired.d.eq(1)]
    other = paired.loc[paired.d.eq(0)]
    co_signed = frame.pressure * frame.price_drop
    risk = {}
    for delay, fee in FEES.items():
        reserve = 125 * candidate.r + fee
        risk[str(delay)] = dict(
            mean_reserve_usd=float(reserve.mean() / 100) if len(reserve) else None,
            fits_120=int(reserve.le(12000).sum()),
            fits_240=int(reserve.le(24000).sum()),
        )
    return dict(
        decisions=len(frame),
        negative_delta=len(candidate),
        zero_delta=int(frame.nq_delta.eq(0).sum()),
        classified_share=float(1 - frame.residual.sum() / frame.nq_volume.sum())
        if len(frame)
        else None,
        incomplete=int(frame.residual.gt(0).sum()),
        ambiguous=int(frame.ambiguous.sum()),
        ambiguous_selected=int(candidate.ambiguous.sum()),
        price_drop=int(frame.open_side.sum()),
        nonzero_signs=int(co_signed.ne(0).sum()),
        same_sign=int(co_signed.gt(0).sum()),
        signal_ic=_ic(frame.pressure, frame.price_drop),
        paired=len(paired),
        missing=len(frame) - len(paired),
        selected_pairs=len(sell),
        selected_bp=_bp(sell),
        other_bp=_bp(other),
        difference_bp=_bp(sell) - _bp(other) if len(sell) and len(other) else None,
        ic=_ic(paired.pressure, paired.response),
        rank_ic=_ic(paired.pressure.rank(), paired.response.rank()),
        price_ic=_ic(paired.price_drop, paired.response),
        risk=risk,
    )


def audit(events, paths):
    """Report price associations and data support. No cohort changes the rule."""
    frame = _panel(events, paths)
    return dict(
        scope="Classified NQ volume is a proxy for ES selling. Endpoints require continuous ES marks. No observed dealer inventory, executable MES quote or funded return.",
        first=frame.date.iloc[0],
        last=frame.date.iloc[-1],
        overall=_summary(frame),
        annual={year: _summary(rows) for year, rows in frame.groupby(frame.date.str[:4])},
        london_0800_et={
            f"{hour:02d}:00": _summary(rows) for hour, rows in frame.groupby("london_et")
        },
        bootstrap=_months(frame, seed=SEED),
    )
