# Model 2 futures snapshots

The [Thinkorswim archive](https://www.kaggle.com/datasets/brtnsmth/intraday-market-data) by brtnsmth (CC0) supplies one value per instrument roughly every three seconds. The ZIP used here has SHA-256 `82b1bd31f1cc1d7b8927dedeb429fb85a0aab4ffa991c07fe88e72100288be88`. The source omits contract months, bid and ask quotes, and exchange update times. Apparent co-movement can reflect capture delays. A recorded price does not guarantee a fill.

Install the repository's `research` extra and run from the repository root with a fresh output directory.

```sh
python -m quant.m2_tape data/tos.zip data/m2
python -m unittest tests.test_m2_tape
```

## Session files

Each `YYYY-MM-DD.npy` file contains a float64 matrix. Read it with `s, es, nq, rty, vix = np.load(path, allow_pickle=False).T`. The four prices are in index points. Optional RTY and VIX are NaN when unavailable.

Timestamps lack offsets. As in the [daytime extractor](snapshots.md), we assume US Eastern wall time. The filename is the weekday on which the session ends. Column `s` increases strictly in whole seconds from 18:00 on the previous calendar day, including Sunday for Monday sessions. Midnight is 21,600, 09:30 is 55,800 and 16:00 is 79,200. The interval ends just before 17:00, so `0 <= s < 82800`. The data retain partial sessions, holidays and repeated prices. Apply the relevant trading calendar and signal eligibility rules downstream.

## Parsing and exclusions

* Select weekly CSVs in matching 2020–2026 folders, including the misnamed September 13, 2024 week. The January 1, 2021 and January 2, 2026 weeks each span two calendar years. Keep both weeks once, ignoring the January 1 duplicate in the 2020 folder, the December 11, 2026 duplicate at the root and the example file.
* Accept comma or tab separation, ISO or US dates, and whole seconds including zero fractional parts. The weeks ending August 14 and 21, 2020 contain minute-only timestamps. Exclude all their rows because the precise observation times are unknown. Reverse three files with descending IDs before checking time order.
* Require labeled ES and NQ in columns three and four when headers exist. For six headerless weeks assume the usual order of ES, NQ and RTY in columns three through five. These weeks end January 1, 8 and 15, 2021, December 26, 2025, February 6 and March 20, 2026. Only an explicit VIX header identifies VIX. The first session with VIX is July 24, 2023.
* Require both ES and NQ on the quarter-point grid within 1,000–100,000. Discard a row if either price moves more than 10% from the last accepted observation of that session. Keep the first accepted sample for each timestamp and reject backward times. Accept RTY on the tenth-point grid within 100–10,000 and VIX above zero through 200. No interpolation, forward filling or back adjustment is applied.
* Exclude six captures from July 22, 2026 at 20:39:26–20:39:41 Eastern (July 23 session), where NQ reverted to 30,068.50. ES, RTY and VIX also reverted to the exact July 10 post-close combination of 7,626, 2,996.7 and 15.03. The source simultaneously recorded anomalous volume changes. This narrow correction identifies the documented records by timestamp and NQ, leaving a 21-second gap.

## Coverage and cautions

The 352 weekly files contain 50,173,833 rows. Exclusions comprise 285,169 timestamps without seconds, 2,113,825 rows outside session hours or dates, 51 invalid price rows, 47 duplicate timestamps and six replayed quotes. That leaves **47,774,735 observations in 1,742 sessions** from January 27, 2020 through December 11, 2026. RTY is present on every retained row. VIX is present on 23,018,616 rows in 839 sessions, including observations when the index is stale.

| Session year | Sessions | Rows | Gaps over 30 s | Weekdays missing within the archive span |
| --- | ---: | ---: | ---: | --- |
| 2020 | 227 | 6,182,879 | 15 | Feb 17–21, Jun 12 and 29, Aug 10–21 |
| 2021 | 256 | 7,008,988 | 9 | Feb 8–12 |
| 2022 | 260 | 7,160,504 | 5 | None |
| 2023 | 245 | 6,745,688 | 4 | Sep 4–15, Dec 4–8 |
| 2024 | 262 | 7,197,528 | 4 | None |
| 2025 | 255 | 6,975,735 | 7 | Apr 15, Jun 30–Jul 4 |
| 2026 | 237 | 6,503,413 | 11 | Apr 20–24, Oct 26–30 |

`audit.json` records the extraction counts. Each row in `coverage.csv` gives the session's observed bounds, internal gaps, optional instrument counts, ES range, largest absolute ES and NQ changes, and the time of the largest ES change. Flat runs end whenever the price changes or a gap exceeds 30 seconds. The `rth_` columns use 09:30–16:00 inclusive before calendar filtering. Reconstructing the 2021–2025 daytime CSVs from the matrices reproduced both [published SHA-256 values](snapshots.md) across 9,932,958 observations.

Coverage statistics describe a completed session and would leak future information if used as same-session predictors. A full row count can conceal stale data. On March 4–6, 2020, ES remained flat throughout 09:30–16:00 as NQ moved. Both remained flat throughout those hours on October 6 and 21–23, 2020 and June 1–4, 2021. November 20, 2026 has an extended flat run followed by a 293-second gap and a 111.25-point ES change. April 14, 2025 has only two overnight rows. The first capture near 18:00 may also retain the prior close. Some flat runs may reflect exchange halts or scheduled closures. The archive alone cannot reliably distinguish these from a stalled feed.
