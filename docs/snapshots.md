# Historical /NQ snapshots

The [Intraday Market Data archive on Kaggle](https://www.kaggle.com/datasets/brtnsmth/intraday-market-data) by brtnsmth (CC0) records Thinkorswim observations about every three seconds. The fourth field is a single /NQ value. It supplies no bid, ask, spread, market depth or MNQ fills. The file does not identify the delivery month for each observation. Contract changes, stale prices and sampling gaps can affect comparisons.

Run from the repository root with Python 3.11 or later.

```sh
python -m quant.snapshots data/tos.zip data/nq.csv
```

The input ZIP has SHA-256 `82b1bd31f1cc1d7b8927dedeb429fb85a0aab4ffa991c07fe88e72100288be88`.

## Selection and cleaning

Source timestamps lack offsets. We interpret them as US Eastern wall time, consistent with Sunday samples starting near 18:00 across seasons. This is an assumption. We preserve actual observations from 09:30:00 through 16:00:00 inclusive on weekdays during 2021–2025. Holidays and early closes require downstream calendar filtering. Prices in the ASCII CSV are integer quarter-point ticks (`nq_ticks` equals four times the /NQ index level). Times retain second precision. We never interpolate, fill gaps or remove flat runs.

Only weekly files in matching year folders are selected, plus the week ending January 2, 2026 to capture December 29–31. Root files and the duplicate January 1, 2021 week under 2020 are excluded. The September 2024 file with suffix `09 013csv.csv` covers September 8–13 and sorts as September 13. Four files have no header. The August 8, 2025 file uses tabs. The weeks ending November 25, 2022 and June 13, 2025 use US dates. Descending IDs identify three reversed files ending February 23 and March 1, 2024 and February 14, 2025.

For each week the extractor rejects malformed or fractional-second timestamps, nonpositive or off-grid prices, duplicate timestamps after the first accepted observation and backwards timestamps. A coarse error check rejects prices outside 1,000–100,000 points or more than 10% away from the prior accepted price on the same day. This guard can miss smaller errors. The merge also enforces strictly increasing timestamps across files.

## Reproduction audit

The 257 selected weekly files contain 36,799,397 data rows. The time and date filters exclude 26,866,434 rows. Five duplicate timestamps are dropped. No remaining rows trigger malformed timestamp, malformed row, invalid price, backwards time or outlier checks.

The output has **9,932,958 observations across 1,277 weekdays**. A separate full scan verified increasing timestamps and integer price fields. The first timestamp is 2021-01-01 09:30:01 and the last is 2025-12-31 15:59:59. The output SHA-256 is `ca17f50dbb4614cbca0f1c2e9f66950554926577ed5c96735b4878255853c087`.

| Year | Observed weekdays | Weekdays with no in-window rows |
| --- | ---: | --- |
| 2021 | 256 | February 8–12 |
| 2022 | 260 | None |
| 2023 | 245 | September 4–8, September 11–15, December 4–8 |
| 2024 | 262 | None |
| 2025 | 254 | April 14–15, June 30–July 4 |

A day counts as observed with even one eligible row. This inventory includes holidays and cannot establish complete intraday coverage.
