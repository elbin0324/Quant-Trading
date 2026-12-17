# Historical SPY, /ES and /NQ snapshots

The [Intraday Market Data archive on Kaggle](https://www.kaggle.com/datasets/brtnsmth/intraday-market-data) by brtnsmth (CC0) records Thinkorswim observations about every three seconds. The third field contains a single /ES value and the fourth a single /NQ value. The sixth field is the observed SPY ETF price in dollars. These fields supply no bid, ask, spread, market depth or fills. An /ES snapshot cannot establish an executable SPY or MES price. The file does not identify the delivery month for each observation. Contract changes, stale prices and sampling gaps can affect comparisons.

Place the ZIP at `data/tos.zip` and run from the repository root with Python 3.11 or later. The default symbol is NQ.

```sh
python -m quant.snapshots data/tos.zip data/nq.csv
python -m quant.snapshots data/tos.zip data/es.csv --symbol ES
python -m quant.snapshots data/tos.zip data/spy-seconds.csv --symbol SPY
```

The input ZIP has SHA-256 `82b1bd31f1cc1d7b8927dedeb429fb85a0aab4ffa991c07fe88e72100288be88`.

## Selection and cleaning

Source timestamps lack offsets. We interpret them as US Eastern wall time, consistent with Sunday samples starting near 18:00 across seasons. This is an assumption. We preserve actual observations from 09:30:00 through 16:00:00 inclusive on weekdays during 2021–2025. Holidays and early closes require downstream calendar filtering. Futures prices in the ASCII CSVs are integer quarter-point ticks (`es_ticks` and `nq_ticks` each equal four times the corresponding futures price). Times retain second precision. We never interpolate, fill gaps or remove flat runs.

Only weekly files in matching year folders are selected, plus the week ending January 2, 2026 to capture December 29–31. Root files and the duplicate January 1, 2021 week under 2020 are excluded. The September 2024 file with suffix `09 013csv.csv` covers September 8–13 and sorts as September 13. Four files have no header. The August 8, 2025 file uses tabs. The weeks ending November 25, 2022 and June 13, 2025 use US dates. Descending IDs identify three reversed files ending February 23 and March 1, 2024 and February 14, 2025.

For each week the extractor rejects malformed or fractional-second timestamps, nonpositive prices, off-grid futures prices, duplicate timestamps after the first accepted observation and backwards timestamps. A coarse error check rejects futures prices outside 1,000–100,000 points and SPY prices outside $100–$2,000. For all three symbols, the extractor drops prices more than 10% away from the previous accepted observation on the same day. This guard can miss smaller errors. The merge also enforces strictly increasing timestamps across files.

## Reproduction audit

The 257 selected weekly files contain 36,799,397 data rows. The time and date filters exclude 26,866,434 rows. Five duplicate timestamps are dropped. No remaining rows trigger malformed timestamp, malformed row, invalid price, backwards time or outlier checks.

Each output has **9,932,958 observations across 1,277 weekdays**. A separate full scan verified increasing timestamps and integer futures price fields. The first timestamp is 2021-01-01 09:30:01 and the last is 2025-12-31 15:59:59. The /NQ output SHA-256 is `ca17f50dbb4614cbca0f1c2e9f66950554926577ed5c96735b4878255853c087`.

| Year | Observed weekdays | Weekdays with no in-window rows |
| --- | ---: | --- |
| 2021 | 256 | February 8–12 |
| 2022 | 260 | None |
| 2023 | 245 | September 4–8, September 11–15, December 4–8 |
| 2024 | 262 | None |
| 2025 | 254 | April 14–15, June 30–July 4 |

A day counts as observed with even one eligible row. This inventory includes holidays and cannot establish complete intraday coverage.

## /ES quality checks

The /ES output SHA-256 is `0b5617f4a10fddc59dc3e5ce7c72c26e337eb090c0ea99edfbf17ab1636015ca`.

All 253 files with headers identify column three as /ES. The four headerless weeks ending January 1, 8 and 15, 2021 and December 26, 2025 use the same assumed layout. Their third-column ranges of 3,653–3,819 in January 2021 and 6,909.25–6,993.50 in December 2025 overlap the ranges in the labeled files for those years. This supports the inferred layout but cannot verify it independently. Header counts below group files by the year of the observations, including the January 2, 2026 file in 2025.

| Year | Headers verified / files | /ES rows | Price range in points | Gaps over 30 s | Flat days |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021 | 49 / 52 | 1,985,200 | 3,653–4,799.75 | 2 | 7 |
| 2022 | 52 / 52 | 2,024,795 | 3,502.50–4,808.25 | 2 | 2 |
| 2023 | 49 / 49 | 1,907,355 | 3,815.50–4,839.50 | 1 | 4 |
| 2024 | 52 / 52 | 2,038,373 | 4,721–6,163.75 | 1 | 4 |
| 2025 | 51 / 52 | 1,977,235 | 4,868–6,993.50 | 1 | 4 |

The most common within-day interval is three seconds in every year. Gap counts compare consecutive observations within a day, so they exclude missing time before the first sample and after the last. Flat days have one distinct observed price across the entire available window. The counts precede holiday filtering. Repeated values alone cannot distinguish an inactive market from a stalled feed.

## SPY quality checks

The SPY output SHA-256 is `83898304f3031cdaee18c8151e7289632a9e0bd230ca6ec4dd4a74049b490589`.

All 253 labeled files identify SPY in column six. The same position is assumed for the four headerless files listed above. The extractor checks dollar bounds with decimal arithmetic and writes the original value to `spy_price`, preserving subpenny digits and trailing zeros. A separate full scan found that every SPY timestamp matched the corresponding /ES timestamp and every price was within bounds.

| Year | Rows | Weekdays | SPY price range (USD) | Rows with fractional cents |
| --- | ---: | ---: | ---: | ---: |
| 2021 | 1,985,200 | 256 | 364.865–478.99 | 424,409 |
| 2022 | 2,024,795 | 260 | 348.13–479.98 | 465,227 |
| 2023 | 1,907,355 | 245 | 377.94–477.52 | 565,579 |
| 2024 | 2,038,373 | 262 | 466.55–609.04 | 523,876 |
| 2025 | 1,977,235 | 254 | 481.89–691.615 | 501,589 |

SPY and /ES share a capture feed. An aligned timestamp permits comparing the two observed prices. It does not establish simultaneous exchange updates or the ability to fill an order at the recorded price.
