# Model 4 volatility, release clocks and MES execution

The [converter](../tools/m4_macro.py) builds two private inputs for January 1, 2020 through December 11, 2026. Only daily index closes and calendar fields enter the files. All source links below were checked without login on December 17, 2026. No historical MES quote stream adequate for an independent fill replay was identified.

## Rebuild

Run from the project root with Python 3.11 or later, an English date locale and fresh output paths. The first command downloads missing source files and caches them. Omit `--fetch` to rebuild offline. `--out PATH` changes the output directory. Keep the source cache and derived files private and check usage rights before sharing. The public endpoints can change. Compare the reported SHA-256 values before using a rebuild.

```sh
python -m tools.m4_macro data/m4sources --fetch
python -m unittest tests.test_m4_macro
```

| Output | Rows | SHA-256 |
| --- | ---: | --- |
| `data/m4macro.csv` | 1,813 | `0532fbd52ce4241409243ec1156dee49091cae33cc36d1f1db19514f00624eb0` |
| `data/m4news.csv` | 497 | `b6d698c470bb89fc44ebc80dcf214854b32cd00328bd1c99dc798885506c75e2` |

## Volatility as of the prior close

Cboe publishes daily [VIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv), [VIX9D](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv) and [VIX3M](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv) histories. These SPX option volatility indices cover roughly one month, nine days and three months respectively. They supply daily context even before the [snapshot VIX series](m2-tape.md) begins in July 2023.

Each Monday through Friday `date` gets the most recent common `asof` date **strictly earlier** than that session date. Preserve holidays here and use the trading calendar separately. All lags are one to four calendar days. For instance, January 2, 2020 uses December 31, 2019. Requiring a shared close avoids mixing dates when VIX alone has a holiday observation. Columns `vix,vix9d,vix3m` give the three closes. `short_ratio` is VIX9D divided by VIX and `term_ratio` is VIX divided by VIX3M. A ratio above one means the shorter horizon has higher implied volatility.

Using a close for the following session assumes the index value was available by the decision time. The files lack publication timestamps and vintage histories. Verify receipt at the prior evening's 18:00 Eastern session open before using these features live. Missing or stale observations beyond four days abort the build.

## Scheduled events

Each `date,s,name` row uses the Eastern release date and whole wall-clock seconds since 18:00 Eastern the previous day. Multiple releases on one date remain separate. No announcement results, surprises, asset returns or rate decisions enter either output.

| Source and field | Name | Eastern time | s | Rows |
| --- | --- | ---: | ---: | ---: |
| BLS Employment Situation | EMPLOYMENT | 08:30 | 52,200 | 83 |
| BLS Consumer Price Index | CPI | 08:30 | 52,200 | 83 |
| BLS Producer Price Index | PPI | 08:30 | 52,200 | 82 |
| BLS Job Openings and Labor Turnover Survey | JOLTS | 10:00 | 57,600 | 83 |
| Federal Reserve statement | FOMC | 14:00 | 72,000 | 55 |
| Chair press conference | FOMC_PRESS | 14:30 | 73,800 | 55 |
| Meeting minutes | FOMC_MINUTES | 14:00 | 72,000 | 56 |

The [BLS annual schedule](https://www.bls.gov/schedule/2024/home.htm) URL takes the four-digit year from 2020 to 2026. The Federal Reserve Bank of San Francisco's [USMPD](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/) supplies Eastern event timestamps and an unscheduled indicator in its [workbook](https://www.frbsf.org/wp-content/uploads/USMPD.xlsx) updated December 10, 2026. Exclude six unscheduled 2020 statements and admit press conferences only on retained meeting days. Minutes use their separate 14:00 release dates. The counts can differ because minutes arrive weeks later.

**Calendar revisions can leak information.** These are retrospective schedules and event timestamps. Neither source records exactly when each schedule became known. For example, the [BLS revision notice](https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm) moved the October 3, 2025 Employment Situation release to November 20. This extract contains only November 20. The [Model 4 context](../quant/m4_market.py) uses events only from 60 seconds to two hours after the listed time. This avoids anticipating the calendar but cannot establish that every release arrived within a minute. Archive actual receipt times for prospective checks. The extract omits other catalysts including PCE, GDP, ISM, speeches and emergency decisions.

## What the data can verify about execution

[CME's Micro E-mini specifications](https://www.cmegroup.com/articles/faqs/micro-e-mini-equity-index-futures-frequently-asked-questions.html) give USD 1.25 per 0.25-point outright MES tick. [IBKR Canada](https://www.interactivebrokers.ca/en/pricing/commissions-futures.php) lists USD 0.25 per contract at the low-volume rate. Its [CME charges](https://www.interactivebrokers.ca/en/accounts/fees/CME.php) show USD 0.35 exchange and USD 0.01 regulatory per side. Together these total **USD 1.22 round trip** under the illustrated terms. Historical fees, personal eligibility and exchange memberships can differ.

Two adverse ticks total raise the modeled cost to **USD 3.72**, four to **USD 6.22**. An unchanged one-tick quote crossed in both directions would cost **USD 2.47** including fees. A simulation that crosses quotes should charge only extra slippage and fees on top of those fills. None of these calculations measures the spread at an actual signal.

The [paired ES/MES seconds](m3-sources.md) and [dated minute archive](m3-volume.md) contain transactions. The [other quote sample](m2-quotes.md) covers ES with uncertain quote construction. A fresh check of [public MES datasets](https://www.kaggle.com/api/v1/datasets/list?search=mes%20futures) returned a minute export and an NQ order book. The [CME Liquidity Tool](https://www.cmegroup.com/tools-information/cme-liquidity-tool.html) advertises aggregate statistics. Verifying fills would require a dated MES contract, synchronized quote updates with size, explicit order arrival times and separate handling of stale or missing quotes. A resting target also needs queue assumptions.

## Breadth and order flow

The local ES, NQ and RTY snapshots can measure agreement between three indices. They cannot count advancing or declining constituents. No validated point-in-time intraday breadth series was identified. The [sampled ES volume](m3-volume.md) cannot classify aggressors. A separate [2024 NQ minute export](https://raw.githubusercontent.com/AllenHegmann999/nq-futures-stats-research/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/research/data/raw_csv/NQ_ticks_2024_1min.csv.gz) has 355,006 rows. Delta equals buy volume minus sell volume throughout, but their sum falls short of total volume on 1,580 rows. The [source notes](https://github.com/AllenHegmann999/nq-futures-stats-research/blob/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/DATA.md) also describe changes in classification. The [NQ converter](../tools/m4_flow.py) handles this feed separately using the repository’s Parquet files. Use only completed, clock-aligned minutes and keep the classification uncertainty visible.
