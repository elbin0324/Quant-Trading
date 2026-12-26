"""Point-in-time visitor history for the focal anchor attached to each order."""

import numpy as np

from . import LEVELS, SOURCE, STATUS, trace

FAMILIES = {
    1: "prior extremes",
    2: "prior close",
    4: "opening range",
    8: "swing",
    16: "moving average",
    32: "premarket",
}


def _round(x):
    return round(float(x), 6)


def _episode(bars, z, day, t, row, through):
    pending = int(row["status"]) == 1
    start = int(row["start"])
    end = t if pending else int(row["end"])
    status = STATUS[int(row["status"])]
    if pending:
        o, h, lows, c, v = bars[start : t + 1].T
        # Same erroneous-wick guard as the native engine. This summary stops at the
        # setup close, even if the visit later develops a very different shape.
        high = np.maximum(o, c)
        low = np.minimum(o, c)
        h = np.where(h > high * 1.01, high, h)
        lows = np.where(lows < low * 0.99, low, lows)
        opened, hi, lo, close = o[0], h.max(), lows.min(), c[-1]
        volume = v.sum()
        quality = z["strength"][day, t]
        activity = z["activity"][day, t]
        adverse = z["adverse"][day, t]
        peak = 0.0
        price = None
    else:
        opened, hi, lo, close = (row[k] for k in ("open", "high", "low", "close"))
        volume, quality, activity, adverse = (
            row[k] for k in ("volume", "quality", "activity", "adverse")
        )
        # Include departure close, exclude next arrival even if it immediately resolves.
        closes = bars[end : through + 1, 3]
        outcome = int(row["direction"])
        price = float(closes.max() if outcome > 0 else closes.min())
        peak = outcome * (price - row["pivot"]) / row["separation"]
    rng = max(0.01, hi - lo)
    evidence = 0.7 * quality + 0.3 * np.clip((peak - 1) / 2, 0.0, 1.0) if not pending else None
    return dict(
        start=start,
        end=end,
        minutes=end - start + 1,
        status=status,
        side=int(row["approach"]),
        outcome=int(row["direction"]),
        o=_round(opened),
        h=_round(hi),
        l=_round(lo),
        c=_round(close),
        volume=int(volume),
        activity=_round(activity),
        quality=_round(quality),
        penetration=_round(adverse),
        peak=_round(peak),
        peak_price=price,
        through=through,
        evidence=None if evidence is None else _round(evidence),
        shape=_round((2 * close - hi - lo) / rng),
        body=_round((close - opened) / rng),
    )


def _detail(bars, z, day, t, ledger, limit):
    anchor = int(z["anchor_id"][day, t])
    if not anchor:
        return None
    rows = ledger[(ledger["anchor_id"] == anchor) & (ledger["t"] <= t)]
    if (
        not len(rows)
        or rows[0]["action"] != 1
        or np.float32(rows[0]["pivot"]) != z["pivot"][day, t]
    ):
        raise ValueError("Map and timeline do not match. Use identical sessions and static levels")
    zone = rows[0]
    born = int(zone["t"])
    mask = int(z["families"][day, t])
    members = [
        dict(
            source=SOURCE[int(row["member"])],
            t=int(row["t"]),
            price=_round(row["member_price"]),
            width=_round(row["member_width"]),
        )
        for row in rows[rows["action"] == 2]
    ]
    for minutes in (20, 50, 200):
        if t >= minutes:
            mean = bars[t - minutes : t, 3].mean()
            if abs(mean - zone["pivot"]) <= zone["width"] + 1.0e-8:
                members.append(
                    dict(source=f"intraday SMA{minutes}", t=t - 1, price=_round(mean), width=0.0)
                )
    gaps = rows["t"][rows["action"] == 5].astype(int).tolist()
    visits = rows[rows["action"] == 3]
    done = rows[rows["action"] == 4]
    current = int(z["status"][day, t])
    past = len(done) - int(current >= 2)
    if past < 0:
        raise ValueError("Invalid timeline")
    ends = rows["t"][np.isin(rows["action"], [3, 5])]

    def complete(row):
        # An unobserved jump terminates the previous chain.
        following = ends[ends > row["end"]]
        stop = int(following[0]) - 1 if len(following) else t
        return _episode(bars, z, day, t, row, stop)

    if current == 1:
        present = _episode(bars, z, day, t, visits[-1], t)
    elif current >= 2:
        present = complete(done[-1])
    else:
        present = None
    previous = [complete(row) for row in done[max(0, past - limit) : past]]
    if present and present["status"] != STATUS[current]:
        raise ValueError("Wrong focal response")
    return dict(
        id=anchor,
        source=SOURCE[int(zone["source"])],
        center=_round(zone["pivot"]),
        width=_round(zone["width"]),
        separation=_round(zone["separation"]),
        published=born,
        age=t - born,
        families=[label for k, label in FAMILIES.items() if k & mask],
        members=members,
        current=present,
        previous=previous,
        previous_count=past,
        gaps=gaps,
    )


def episodes(data, zones, entries, limit=4):
    """Return JSON-ready histories aligned to a DataFrame or mapping of day and t.

    Each completed bar t is a zero-based start index from the regular open.
    The current episode is separate from up to limit earlier completed ones.
    If no anchor is visible the corresponding list item is None.
    """
    d = np.asarray(entries["day"])
    t = np.asarray(entries["t"])
    if (
        int(limit) != limit
        or limit < 0
        or d.ndim != 1
        or t.shape != d.shape
        or np.any((d < 0) | (d >= len(data["dates"])) | (t < 0) | (t >= 390))
        or not np.all(d.astype(int) == d)
        or not np.all(t.astype(int) == t)
    ):
        raise ValueError("Expected valid session indices, minute indices and a nonnegative limit")
    answers = [None] * len(d)
    # Render one native trace per date through its last requested minute. The
    # individual event filter and price slices independently enforce each cutoff.
    for day in np.unique(d).astype(int):
        idx = np.flatnonzero(d == day)
        stop = int(t[idx].max())
        window = slice(max(0, day - 1), day + 1)
        levels = {k: data[k][window] for k in LEVELS if k in data}
        good = data["valid"][window].copy()
        good[-1, stop + 1 :] = False
        log = trace(data["dates"][window], data["bars"][window], good, levels=levels)
        log = log[log["day"] == len(good) - 1]
        for i in idx:
            answers[i] = _detail(data["bars"][day], zones, day, int(t[i]), log, int(limit))
    return answers
