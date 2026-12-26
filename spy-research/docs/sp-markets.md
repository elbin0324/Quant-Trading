# S&P 500 instruments and costs at IBKR Canada

The [study](sp-protocol.md) tests **100 shares of SPY**. It uses the same signal times for a separate futures comparison. All amounts below are USD. Prices illustrate the arithmetic. Public terms were checked on 17 December 2026. No account permissions, margin limits or actual executions were verified.

## What the symbols represent

[SPX](https://www.spglobal.com/spdji/en/indices/equity/sp-500/) is the cash S&P 500 index. You [cannot buy an index directly](https://www.investor.gov/introduction-investing/investing-basics/investment-products/mutual-funds-and-exchange-traded-4). [SPX options](https://www.cboe.com/tradable-products/sp-500/spx-options/) are separate derivatives. An index print supplies neither an executable ETF price nor a futures quote.

| Instrument and assumed size | Illustrative price | Exposure | One price step | Gross loss on a 1% adverse move |
| --- | ---: | ---: | ---: | ---: |
| [SPY](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy), 100 ETF shares | 700 | 70,000 | 0.01 per share = 1.00 | 700 |
| [MES](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500/specs), 1 Micro E-mini | 7,000 | 35,000 | 0.25 points = 1.25 | 350 |
| [ES](https://www.cmegroup.com/markets/equities/sp/e-mini-sandp500/specs), 1 E-mini | 7,000 | 350,000 | 0.25 points = 12.50 | 3,500 |

SPY tracks the index through a fund listed on NYSE Arca. Distributions, expenses and the market price of the shares affect returns. The one-cent step is a modeling convention for SPY. Preserve sub-cent prints and check [venue price increments](https://www.interactivebrokers.com/docs/tws-api/doc/orders/minimum-price-increment) for the relevant date. [The SEC delayed the half-cent change](https://www.govinfo.gov/content/pkg/FR-2026-06-15/html/2026-11997.htm) until the first business day of November 2027.

MES and ES are financially settled CME futures worth 5 and 50 dollars per point respectively. A futures price can differ from SPX as financing, dividends and time to expiry change. The table shows exposure before leverage. Margin requirements vary and losses can exceed the initial deposit. Compare each result against its own exposure.

## Cost of entering and exiting

The base case adds one cent per share or one outright tick to each purchase and subtracts the same amount from each sale. That penalty covers spread and slippage together. Stress doubles the penalty. The figures below include entry and exit.

| Size | Round-trip fees | Base spread and slippage | Base total | Stress total |
| --- | ---: | ---: | ---: | ---: |
| 100 SPY at a 700 sale price | 3.46 | 2.00 | **5.46** | **7.46** |
| 1 MES | 1.22 | 2.50 | **3.72** | **6.22** |
| 1 ES | 4.48 | 25.00 | **29.48** | **54.48** |

At these prices a six-cent favorable move in SPY earns 6.00 gross and about 0.54 net in the base case. Both futures need three favorable ticks to cover base costs. Each would need five under stress.

- **SPY.** [IBKR Canada's fixed US stock and ETF schedule](https://www.interactivebrokers.ca/en/pricing/commissions-stocks.php) charges 0.005 per share with a 1.00 order minimum and a 1% cap. For one 100-share order each way at these prices, model 2.00 commission, 0.000003 per share per side for the Consolidated Audit Trail, a 0.02 sale reserve and 0.0000206 times the sale value. Use the opening sale on a short. At 700 that gives `2 + 0.0006 + 0.02 + 1.442 = 3.4626` before rounding.
- **Dates matter.** The [SEC fee](https://www.sec.gov/rules-regulations/fee-rate-advisories/2026-2) rose from zero to 20.60 per million sold on 4 April 2026. FINRA [paused its trading activity fee](https://www.govinfo.gov/content/pkg/FR-2026-09-23/html/2026-19392.htm) for October–December 2026. The reserve rounds up the [scheduled 2027 rate](https://www.govinfo.gov/content/pkg/FR-2026-09-23/html/2026-19393.htm) of 0.000195 per share sold. The study applies these assumptions across years for comparability. Actual historical bills, routing and tiered fees will differ.
- **Futures.** For an outright at standard non-member rates, add [execution](https://www.interactivebrokers.ca/en/pricing/commissions-futures.php), [exchange and regulatory charges](https://www.interactivebrokers.ca/en/accounts/fees/CME.php) on each side. MES costs `0.25 + 0.35 + 0.01 = 0.61`. ES costs `0.85 + 1.38 + 0.01 = 2.24`.

The study uses SPY minute opens and ES price snapshots. MES inherits ES price changes as a proxy. These data cannot establish actual spreads, order priority or available MES size. A simulation buying at the ask and selling at the bid already includes the spread. Add only incremental slippage in that case. The totals exclude data subscriptions, financing, stock borrow, taxes and [currency conversion](https://www.interactivebrokers.ca/en/pricing/commissions-spot-currencies.php). Track CAD conversion separately.

## Canadian account and market data checks

1. In [Client Portal → Settings → Trading Permissions](https://www.ibkrguides.com/clientportal/tradingpermissions.htm), check United States stocks for SPY and United States futures for MES or ES. [IBKR Canada's API order restriction](https://www.interactivebrokers.com/docs/tws-api/doc/notes-limitations/tws-api-limitations#canadian-residents-restricted-from-programmatically-trading-canadian-products) covers Canadian marketplaces. These US instruments remain subject to account approval.
2. Confirm the account supports the simulated direction. [RRSP and TFSA rules](https://www.interactivebrokers.ca/en/accounts/rsp_tfsa_information.php) require fully paid purchases and exclude margin trading. Their published eligible lists omit futures and short stock. SPY shorts depend on [borrow availability](https://www.interactivebrokers.ca/en/trading/short-securities-availability.php) and approval. Check [margin and liquidation risk](https://www.interactivebrokers.ca/en/trading/margin.php) separately.
3. Check [IBKR's subscription examples](https://www.interactivebrokers.com/docs/market-data/popular-market-data-subscriptions) and [Canadian pricing](https://www.interactivebrokers.ca/en/pricing/market-data-pricing.php). Illustrative monthly non-professional rates are **Network B L1 for SPY, 1.50**, **CME Real-Time L1 for MES and ES, 1.55**, and **Cboe Streaming Market Indexes for SPX, 3.50**. SPX data is optional for this study. Free US stock quotes cover selected venues and can differ from the consolidated market.
4. Follow the [read-only paper setup and API acknowledgements](spy-ibkr.md) and [SPY options setup](spy-options-ibkr.md). Verify the paper account and its shared data access. [IBKR data terms](https://www.interactivebrokers.com/docs/market-data/faq) restrict storage and sharing. Keep captures and reports private.
5. Match [US SPY](https://www.interactivebrokers.com/docs/tws-api/contracts/stocks) to `STK / SMART / ARCA / USD` and verify the [contract ID](https://www.interactivebrokers.ca/en/trading/products-exchanges.php) against `756733`. Disable [sending US stock data in lots](https://www.ibkrguides.com/traderworkstation/resources/images/api1.png) and verify share volumes. [IBKR historical trade bars](https://www.interactivebrokers.com/docs/tws-api/doc/md/historical-bars) adjust for splits and leave dividend gaps intact. The study uses only full [09:30–16:00 Eastern sessions](https://www.nyse.com/trade/hours-calendars), excluding early closes.
6. For futures, verify the dated CME contract, [roll](https://www.cmegroup.com/trading/equity-index/rolldates.html) and last trading day for [MES](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500/calendar) or [ES](https://www.cmegroup.com/markets/equities/sp/e-mini-sandp500/calendar). Normal [Globex](https://www.cmegroup.com/trading-hours) hours run Sunday 18:00 to Friday 17:00 Eastern with a daily 17:00–18:00 break. Quarterly contracts normally stop trading at 09:30 Eastern on the third Friday. Holidays, [halts](https://www.nyse.com/trade/trading-information) and [price limits](https://www.cmegroup.com/trading/price-limits.html#equityIndex) can interrupt the assumed execution window.
