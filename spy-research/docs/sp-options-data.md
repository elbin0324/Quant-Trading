# SPY options data for gamma and strike concentrations

**I found no verified free 2023–2025 history of SPY open interest by strike and expiry from OCC or IBKR.** A current chain cannot reconstruct expired contracts. The [SPY share recorder](spy-ibkr.md) captures the underlying ETF only. The study uses options as information for SPY share signals and requires no option orders.

## What the public OCC reports contain

I checked the following [OCC batch reports](https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing) on 17 December 2026.

| Report | Sample check | Implication |
| --- | --- | --- |
| [Series Search](https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing/series-search-batch-processing) | The [SPY download](https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPY) contained 6,452 unique strike and expiry pairs under the exact root `SPY`, with separate call and put open interest (OI). Other roots included `2SPY` and `4SPY`. | The documented inputs are symbol and symbol type. There is no historical date selector. The text file gives expiry dates but no explicit settlement or publication timestamp. |
| [Daily Open Interest](https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing/daily-open-interest) | January 2023 and December 2025 downloads contained market-wide daily totals by product category. | Neither has SPY, strike or expiration fields. |
| [Volume Query](https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing/volume-query-batch-processing) | The 15 December 2025 SPY query for the 19 December expiry returned traded quantities by account type, call or put, and exchange. | No strike, open/close indicator or OI field. |

The series file retrieved shortly after midnight Eastern still contained the previous day's expiry. A retrieval date alone cannot establish the settlement date. [OCC's terms](https://www.theocc.com/specialpages/legal/terms-and-conditions) restrict automated access and redistribution. No bulk archive was collected.

## What can move during the day

[OCC's series notes](https://www.theocc.com/OCC/api/configs/seriesSearchConfigs/seriesSearch.json) describe prior-settlement OI. [OCC's investor education FAQ](https://www.optionseducation.org/referencelibrary/faq/general-information) explains why volume cannot update it. Trades can open, close or transfer a position. Even on expiration day, the morning figure omits new intraday positions.

With a fixed contract universe, a wall defined by maximum OI stays fixed until OI updates. A **gamma-weighted** wall can shift as the ETF price, time remaining or implied volatility changes. For a standard [100-share ETF option](https://www.theocc.com/clearance-and-settlement/clearing/etf-options), an unsigned estimate of the change in dollar hedge exposure for a 1% spot move is `gamma × OI × 100 × spot² × 0.01`. Gamma here measures delta change per dollar of SPY. Sum by strike across preselected expiries. Exclude adjusted deliverables unless explicitly modeled.

[Long calls and long puts both have positive gamma](https://www.optionseducation.org/advancedconcepts/gamma). OI reveals neither the dealer's side nor actual hedge trades. Subtracting put exposure from call exposure imposes a sign assumption. Track changes in covered contracts separately so a missing quote, an expiry roll or a moving strike window cannot masquerade as repositioning.

## Prospective data through IBKR Canada

1. Follow the [paper and API setup](spy-ibkr.md) and [SPY options setup](spy-options-ibkr.md). Check [entitlements](https://www.interactivebrokers.com/docs/market-data/popular-market-data-subscriptions) for the paper username. [Canadian prices](https://www.interactivebrokers.ca/en/pricing/market-data-pricing.php) list OPRA L1 at USD 1.50/month for eligible non-professionals and Network B L1 for SPY at USD 1.50/month before waivers or tax. [IBKR Greeks](https://www.interactivebrokers.com/docs/tws-api/doc/md/option-greeks) require both underlying and option data. Account-specific access and live callbacks remain untested.
2. Discover [option chains](https://www.interactivebrokers.com/docs/tws-api/doc/contracts/option-chains) with `reqSecDefOptParams`. Qualify each intended expiry, strike, right and multiplier. Some strike and expiry combinations are invalid. A partial chain supports conclusions only about the covered strikes.
3. Request [streaming market data](https://www.interactivebrokers.com/docs/tws-api/doc/md/streaming-data) on each qualified option using `reqMktData` with generic tick `101` and `snapshot=False`. Read `tickSize` 27 for call OI and 28 for put OI. Generic tick 100 is volume. Capture model gamma via `tickOptionComputation` 13 with the associated underlying price. Keep missing OI distinct from an explicit zero. Reject delayed data and stale quotes. A callback receipt time does not date the OI.
4. Budget [shared TWS and API lines](https://www.interactivebrokers.com/docs/market-data/market-data-lines) and [request pacing](https://www.interactivebrokers.com/docs/tws-api/doc/pacing-limitations). Defaults are 100 concurrent lines and 50 requests per second. Staggered requests do not yield a simultaneous full chain. Keep captures private under the [API data terms](https://www.interactivebrokers.com/docs/market-data/faq).

## Historical replay

[IBKR excludes expired options and end-of-day option history](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations). A licensed alternative is [Cboe DataShop's Option EOD Summary](https://datashop.cboe.com/option-eod-summary), available from 2012. Its optional 15:45 Eastern Greeks cannot inform morning decisions. [Option Quote Intervals](https://datashop.cboe.com/option-quote-intervals) offers intraday Greeks and OI as add-ons. Intraday files have a stated 15-minute delivery delay.

The [DataShop FAQ](https://datashop.cboe.com/faqs) says each session's OI comes from the prior night's OCC processing. Preserve settlement date, quote time, publication time and first usable time separately. Use only information available by the signal cutoff. Skip observations with unverified timing or inadequate coverage.
