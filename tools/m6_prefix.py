"""Compare Model 6 decisions and static controls against replays on truncated inputs."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd

from quant import m6_levels, m6_panel
from quant.m3_replay import tape
from quant.m4_replay import DATA
from quant.m6_levels import CLOSE, OPEN, RELEASE
from tools.m5_prefix import earlier_books, truncate

# Select by clock and input availability only. Include the 2021 halt change,
# a missing growth observation, a daylight-saving transition and a wall at :02.
DAYS = (
    "2020-01-31",
    "2020-04-23",
    "2021-06-25",
    "2021-06-28",
    "2021-07-07",
    "2021-11-08",
    "2022-04-14",
    "2023-10-20",
    "2024-10-01",
)
KEYS = {"events": ["s"], "controls": ["s", "book"], "menu": ["start", "book", "level"]}


def saved(day):
    """Project only the inputs known at publication or contact, excluding all exit paths."""
    result = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for name in KEYS:
            path = m6_panel.STORE / f"{day[:4]}-{name}.parquet"
            table = db.read_parquet(str(path)).filter(f"date = '{day}'")
            fields = table.columns
            if name == "events":
                fields = [*m6_panel.META, *(k for k in fields if k.startswith("x_"))]
            elif name == "controls":
                fields = [
                    *m6_panel.META,
                    "book",
                    "anchor",
                    "distance",
                    "strike",
                    *m6_levels.features({}, 0),
                ]
            result[name] = table.project(",".join(f'"{k}"' for k in fields)).df()
    return result


def cutoffs(tables):
    """Check both menu releases, each static entry, new maps and late eligibility."""
    cuts = {OPEN - 1, OPEN, OPEN + 2, RELEASE - 1, RELEASE, RELEASE + 2, 57602, CLOSE, 80102}
    main = tables["events"].s
    for left, right in (
        (0, OPEN),
        (OPEN, RELEASE),
        (RELEASE, 57600),
        (57600, CLOSE),
        (80100, 81000),
    ):
        matches = main[(main >= left) & (main < right)]
        if len(matches):
            cuts.add(int(matches.min()))
    cash = main[(main >= RELEASE) & (main < CLOSE)]
    if len(cash):
        cuts.add(int(cash.loc[(cash % 300).idxmin()]))
    cuts.add(int(main.max()))
    for s in tables["controls"].s:
        cuts.update((int(s) - 1, int(s)))
    if (main >= 80100).any() or tables["events"].date.iloc[0] in ("2021-06-25", "2021-06-28"):
        cuts.add(81002)
    return sorted(cuts)


def inputs(day, s, folder):
    """Leave fixed-shape future option slots blank and supply only the prior full cash day."""
    truncate(day, s, folder)  # ES bars, flow, Model 3 maps, volatility closes and news
    previous = m6_levels._previous(day[:4])[day]
    if previous >= day:
        raise AssertionError("Invalid predecessor")
    file = Path("m3bars") / f"{previous}.npy"
    (folder / file).write_bytes((DATA / file).read_bytes())
    w = m6_levels.load_walls(day, DATA)
    if w is not None:
        boundaries = OPEN + 300 * np.arange(78)
        for key in ("puts", "stamp", "es", "spot", "basis", "call_wall"):
            w[key][boundaries > s] = np.nan
        if np.any(w["stamp"] >= boundaries):
            raise AssertionError("Contemporaneous quote at options publication")
        (folder / "m6walls").mkdir()
        np.savez(folder / "m6walls" / f"{day}.npz", **w)


def compare(day, s, name, reference, records):
    """Compare every available row, including an empty interval and its boundaries."""
    keys = KEYS[name]
    expected = reference[reference[keys[0]] <= s]
    # An earlier mark can queue an item before its release. Its start must
    # still be honored, and zero premature contacts are allowed.
    if name == "menu":
        records = [item for item in records if item["start"] <= s]
    if not records and expected.empty:
        return
    label = f"{day} at {s}, {name}"
    actual = pd.DataFrame.from_records(records)
    if set(actual.columns) != set(expected.columns):
        raise AssertionError(f"Unexpected schema or missing records in {label}")
    pd.testing.assert_frame_equal(
        actual[expected.columns].sort_values(keys, ignore_index=True),
        expected.sort_values(keys, ignore_index=True),
        check_dtype=False,
        check_exact=True,
        obj=label,
    )


def check(day):
    tables = saved(day)
    a, _ = tape(DATA, day, False)
    prior = earlier_books(day)
    cuts = cutoffs(tables)
    for s in cuts:
        prefix = a[: a[:, 0].searchsorted(s, side="right")].copy()
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            inputs(day, s, folder)
            _, *rows = m6_panel.observe(day, prefix, prior, folder=folder)
        for (name, reference), replay in zip(tables.items(), rows, strict=True):
            compare(day, s, name, reference, replay)
    main, controls = tables["events"], tables["controls"]
    wall = controls[controls.book.isin(["put", "strike"])]
    return Counter(
        replays=len(cuts),
        events=len(main),
        controls=len(controls),
        menu=len(tables["menu"]),
        event_at_cut=int(main.s.isin(cuts).sum()),
        control_at_cut=int(controls.s.isin(cuts).sum()),
        after_1615=int((main.s >= 80100).sum()),
        main_growth=int(main.x_fixed_put_ok.sum()),
        wall_missing=int((wall.growth_ok == 0).sum()),
        rotated=int(wall.rotated.sum()),
        release_plus_two=int((wall.s == RELEASE + 2).sum()),
        **Counter(controls.book),
    )


def run():
    total = Counter()
    for day in DAYS:
        counts = check(day)
        print(day, dict(counts), flush=True)
        total.update(counts)
    cases = (*m6_panel.BOOKS, "after_1615", "wall_missing", "rotated", "release_plus_two")
    if total["controls"] != total["control_at_cut"] or not all(total[k] for k in cases):
        raise AssertionError("Missing expected test cases")
    print("Prefix checks passed", dict(total))


if __name__ == "__main__":
    run()
