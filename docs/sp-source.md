# SPY minute data audit, 2009–2025

**Outlying prints can create false sweeps.** A single print can set the previous day's range or trigger a breach. These bars contain no quotes, order flow or evidence that a stop traded. See the [study protocol](sp-protocol.md) for the separate check on extreme prices.

## Provenance and permitted use

The [prsdro/spy export](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/data/candles_1m.csv.gz) matches the local compressed file, SHA-256 `371ed38b698322bd0119f2de34a984da524145b356c4dc8578dedc4db9406dc8`. The [README](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/README.md#license) describes educational and research use. It provides no explicit market-data redistribution grant. Keep the file private and verify vendor rights before redistribution or commercial use.

The [importer](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/ingest.py) reads monthly CSVs of uncertain origin. Rows run backwards within months until October 22, 2025, when ordering switches to ascending, consistent with the [Massive update script](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/fetch_massive.py). Sort timestamps before calculating levels.

## Calendar and integrity

Treat offset-free timestamps as minute starts in `America/New_York`. This agrees with the [source's session filter](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/aggregate.py), the volume jump at 09:30 and the timestamp comparison below. The 15:59 close can differ from the closing auction.

The XNYS calendar in `exchange_calendars` 4.13.4 identifies 36 early closes, which the study excludes. **4,191 of 4,240 full sessions** have exactly one bar per minute from 09:30 through 15:59, before history requirements. All 744 full sessions in 2023–25 pass this count.

| Affected dates | Regular-session issue |
|---|---|
| July 2016 | All 20 dates duplicated exactly, adding 7,800 rows |
| August 2016 | All 23 dates absent |
| March 9, 12, 16 and 18, 2020 | 14 minutes missing each, consistent with market-wide halts |
| April 12 and May 5, 2021 | 52 and 5 minutes missing respectively |

Across 1,652,077 distinct scheduled minutes, including partial and short days, all prices were positive and consistent with their ranges. Volumes were positive integers. Three bars were flat. No consecutive minutes repeated all five values, though unchanged closes lasted up to eight minutes. Preserve four decimal places because 841,456 bars contain sub-cent prices.

## Cross-checks

- **Extremes.** On complete full dates, 215 bars across 75 days had a high above 101% of both open and close or a low below 99% of both. The file retains these extremes. On May 25, 2023 at 15:29 ET, the low was USD 393.84 versus USD 415.26 in [charafovic's FirstRateData-labelled sample](https://www.kaggle.com/datasets/charafovic/spy-intraday-data). Both closes were USD 415.29.
- **Volume.** The two files agree on all four prices in 97,095 of 97,526 shared regular minutes from September 30, 2022 through September 29, 2023. They may share an upstream source. Volumes matched in 62,161 of 62,220 minutes through May 19, 2023. From May 22 onward, none of 35,306 volumes matched. The median ratio of local to comparison volume rose to 1.125. A reporting change can inflate recent volume ranks.
- **Distributions.** [State Street](https://www.ssga.com/us/en/intermediary/resources/documents/etf-dividend-distributions) and [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=1230768000&period2=1767225600&interval=1d&events=div%2Csplits) agree on 68 ex-dividend dates. Yahoo reports no splits. Across 4,211 full dates after collapsing exact duplicates for this check only, median absolute differences against Yahoo's daily close were USD 0.02 unadjusted and USD 29.50 dividend-adjusted. Cash distributions can move prices through the previous day's levels mechanically.
