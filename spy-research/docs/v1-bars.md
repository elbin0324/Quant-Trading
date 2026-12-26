# SPY minute bars through December 16, 2026

**All 93,810 scheduled minutes are present** across 241 XNYS sessions in 2026 through December 16. The original `data/spy.csv.gz` already covers January 2 through April 9. The private extension `data/spy-2026.csv.gz` adds 67,680 bars across the next 174 sessions. November 27 closes at 13:00 ET and accounts for 210 of the minutes. A study restricted to full sessions has 240 dates before further eligibility checks.

**Volume is unreliable on December 14–16.** Yahoo Finance's minute totals were respectively 2.51, 1.48 and 2.50 times its own [daily totals](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=1767225600&period2=1797465600&interval=1d&events=div%2Csplits). The archive retains the reported values. Exclude these dates from volume-sensitive conclusions. The last minute closes differ from the daily closing prices by $0.04, $0.04 and $0.06. Closing auctions can account for differences.

## Coverage

All timestamps are minute starts in America/New_York. The extension includes only scheduled minutes from 09:30 through 15:59, ending at 12:59 on the short day. The converter checks positive finite prices, valid high and low ranges, positive whole-share volumes and exactly one row per scheduled minute. It does not fill missing prices.

| 2026 period | Source | Regular minutes |
|---|---|---:|
| January | Original archive | 7,800 |
| February | Original archive | 7,410 |
| March | Original archive | 8,580 |
| April 1–9 | Original archive | 2,340 |
| April 10–30 | Alpaca SIP | 5,850 |
| May | Alpaca SIP | 7,800 |
| June | Alpaca SIP | 8,190 |
| July | Alpaca SIP | 8,580 |
| August | Alpaca SIP | 8,190 |
| September | Alpaca SIP | 8,190 |
| October | Massive | 8,580 |
| November | Marilux | 7,620 |
| December 1–11 | FirstRateData | 3,510 |
| December 14–16 | Yahoo Finance | 1,170 |

## Sources and cross-checks

- The [original archive](sp-source.md) matches the latest available [prsdro export](https://github.com/prsdro/spy/blob/09cc844a24d73fa0162ec9b27942f85868020573/data/candles_1m.csv.gz). The existing file is unchanged.
- [Alpaca SIP Parquet](https://github.com/xcollantes/open-extremes/blob/d4105f6dd493722f40244de05fa42d67d11bd63e/notebooks/data/SPY_1Min_2023-01-01_2026-10-01.parquet) uses [raw prices](https://github.com/xcollantes/open-extremes/blob/d4105f6dd493722f40244de05fa42d67d11bd63e/notebooks/utils/alpaca_bars.py). A [second export](https://github.com/quantarram/quant-regime-research/blob/d4148e2f61899a8f1b75059a634d491a0398e7a0/notebooks/ai_stocks_cpe/intraday/intraday_spy_1m.parquet) from the same vendor matches every OHLCV value across 72,930 scheduled minutes from January through September. Against the original archive, 26,106 of 26,130 closes and 13,192 volumes agree. The largest difference between corresponding highs or lows is $2.43. A change in source can affect sweep and volume signals.
- [Massive snapshots](https://github.com/fartzy/stock-picker/tree/44eeac4ecbdec19d2ca4dd536823678bbda94652/research/intraday_context_2026_11_11/sources) carry `adjusted=false`. The October bars come from the SPY windows beginning September 5 and October 3. Round fractional share counts to the nearest whole share. All five fields then agree with Marilux for all 1,950 overlapping scheduled minutes in the separate October 31–November 6 snapshot. The September overlap with Alpaca agrees on 6,616 of 6,630 closes.
- [Marilux, marilux.dev](https://www.kaggle.com/datasets/mollqueena/us-stocks-etfs-1-minute-and-daily-bars/versions/2) supplies `minute/SPY_1min_adj_2026-11-01_2026-11-30.csv`. The sample's adjustment reference is November 30. No split or distribution occurred in November, so the month's price factors are one.
- [FirstRateData sample](https://x01.frd-data.com/frd_sample_etf_SPY.zip) contains `SPY_1min_sample.csv` through December 11. No split occurred over this split-adjusted window. Of 600 shared scheduled minutes with Marilux on November 27 and 30, 597 closes match and no volumes match.
- [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=1796860800&period2=1797465600&interval=1m) supplied raw quote fields rounded to four decimal places. During December 10–11, 737 of 780 rounded closes agree with FirstRateData. No volumes agree.

## Private rebuild

The local source folder holds the unmodified SPY extracts. Rolling samples and short-history endpoints may no longer serve these snapshots. The converter pins the required files by SHA-256. It needs the research dependencies and DuckDB 2.0.1 for the Parquet import. Running the study against the existing gzip does not require DuckDB.

```sh
python -m quant.v1_bars data/spy-2026-sources data/spy-2026.csv.gz
gzip -dc data/spy-2026.csv.gz | sha256sum
```

The decompressed CSV has SHA-256 `dfbea485ab1c42e45bf70c5ca4bfb7d5784accd5eca2e43241b6d43fa16c5600`. Keep all inputs and extracts private. Public availability does not establish redistribution rights. Marilux allows research with attribution. Check vendor terms before sharing any bars or using them commercially.
