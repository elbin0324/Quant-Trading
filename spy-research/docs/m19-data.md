# V19 · What data would distinguish a signal from a simulation artifact?

**First establish that the quotes needed to value an order are observable.** The research has no synchronized historical subscriber receipts for both dated ES transactions and MES quotes across 2019–26. The added one-second tests measure trade marks for a few weeks. No attempt was made to convert a minute bar into sixty observed prices. No purchase, account creation or broker connection occurred.

## What is already available

| Source | Actual resolution and span | Use |
|---|---|---|
| [Thinkorswim archive](m2-tape.md) | Typically three-second snapshots, 2020–Dec 2026 | Seed in 2020. V16–17 annual forecasts and 1,482 evaluation dates beginning in 2021. |
| [ES minute coverage](m3-volume.md) | Jan 2019–Jul 2026, with a [dated 2019 cross-check](m3-sources.md) | Bar context, alignment and volume. A minute high and low do not provide an ordering. |
| [Novak dated contracts](m18-passive.md) | Minute OHLC for 259 session dates in 2023–24 after prior-volume selection | Conditional trade-through bounds. No queue position. |
| [TopstepX period](m3-sources.md) | Partial paired ES and MES one-second bars, Mar–Apr 2026 | 23 partial dates for discrepancy runs and 20 eligible dates for first visits. No instrument IDs or quotes. |
| [ES transaction archives](m18-ticks.md) | Individual ES trades in Dec 2023 and Jul 2026, 16 eligible dates | Repeat the detector on one-second closes. No MES market on these dates in this test. |

## Options within the stated budget

1. **Use the existing IBKR paper account first if live data rights are already available.** Check permissions for the particular instruments and API login in [IBKR's documentation](https://www.interactivebrokers.com/campus/ibkr-api-page/market-data-subscriptions/). The [recorder](m4-capture.md) is local and read-only. Never send credentials or enable trading to run these tests. The IBKR connector lists price history and futures lookup. That does not establish support for synchronized historical tick-by-tick data. [IBKR's older API limitations page](https://interactivebrokers.github.io/tws-api/historical_limitations.html) also describes bar-size and expired-contract restrictions. Verify current limits before planning a backfill.
2. **Check Databento credits before spending.** The [provider FAQ](https://databento.com/docs/faqs/usage-pricing-and-data-credits) lists $125 in historical credits for eligible new users, shared per team and valid six months. [CME coverage](https://databento.com/docs/venues-and-datasets/glbx-mdp3) includes the required period. Use [get_cost](https://databento.com/docs/api-reference-historical/metadata/metadata-get-cost) to estimate specific dated ES trades and same-expiry MES [MBP-1](https://databento.com/docs/schemas/mbp-1) before requesting any data. Coverage, fees and remaining credit depend on the account. A full month or history within the budget has not been verified. One past example for measuring data quality is ESZ5 and MESZ5 in October 2025. That month was already seen by the older research. Keep future scoring dates separate.
3. **Sierra Chart is a lower-cost lead for trade reconstruction.** Its [Base Standard Package 3](https://www.sierrachart.com/index.php?page=doc/Packages.php#StandardPackage) lists USD 26 per month. Check [historical CME availability](https://www.sierrachart.com/index.php?page=doc/SierraChartHistoricalData.php#CMEGroupHistoricalIntradayData) and [export semantics](https://www.sierrachart.com/index.php?page=doc/ImportExport.html#FormatOfExportedData) for the exact contracts. A tick export can provide bid and ask at trade time. It can miss intervening quote changes and use milliseconds to order records. Verify rights for external use before buying. It does not establish our receipt times.

Vendor datasets require a separately validated adapter. Do not put exchange timestamps into a subscriber receipt field. Session identity, roll, expiry, event sequence, spread, displayed quantity, missing moments and the timestamp available to the model all matter. A carried [one-second BBO](https://databento.com/docs/schemas/bbo) is different from a fresh packet. Execute marketable paper simulations against the appropriate quote side and debit extra slippage once. Passive fills require additional queue evidence.

## How research changed the tests

* [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402) related short-run stock price changes to order-flow imbalance. That raises the question of whether the response happened before the order arrived. V19 explicitly separates the ES movement that preceded the decision. Its two displayed MES sizes cannot reconstruct all order events.
* [Gould and Bonart](https://arxiv.org/abs/1512.03492) test queue imbalance against the next mid-price move on Nasdaq stocks. That prediction horizon is shorter than a six-second order delay. We record size imbalance as a diagnostic and make no direct inference about an executable futures payoff.
* [Nagel](https://www.nber.org/papers/w17653) links equity reversal returns, liquidity supply and volatility. This motivates separating passive entry, adverse selection and price drift. It does not establish a profitable intraday futures trade or the sign of dealer gamma.

## A separate read-only quote experiment

For a displayed-price check only, the existing recorder accepts an optional mode. After completing all [paper safeguards](m4-capture.md), select the actual liquid quarterly contract, prepare a private directory and use a new filename. The month below is an example.

```sh
python -m quant.m4_capture --both-books --month 202703 --output data/both-books.csv
python -m quant.m18_quotes data/both-books.csv
```

This requests ES and MES bid/ask, so it cannot feed the V19 ES Last detector. The diagnostic checks whether the ES midpoint lies above the MES ask or below its bid. It follows the original side to 0, 6 and 12 seconds, distinguishing endpoint advantage from continuity, stale observations and right censoring. The above-fee count asks whether a hypothetical return to parity would cover $1.22, and the extra-tick sensitivity uses $2.47. A spread already crossed on entry is included in the price. These are overlapping seconds and display conditions, never fills, independent episodes or a prediction of net profit.
