# Historical SPY quote check

This optional, offline check asks how much simulated SPY results change when both fills must cross a historical consolidated spread. It keeps the recorded trade schedule fixed. It cannot reconstruct live fills, queue position, routing, feed latency, order acknowledgements, changing depth or partial fills. It does not refit models, rerun daily stops or change the research verdict.

With the research dependencies installed, run from the repository root.

```sh
.venv/bin/python -m quant.sp_quote_check artifacts/spy/gamma-trades.csv local_quotes.csv --out runs/quote-check
```

The first argument can also be a `seconds-trades.csv` ledger. Required columns are `date` (YYYY-MM-DD), `model`, `side` (1 long, -1 short), `entry_time`, `exit_time` and `net` (original simulated USD after costs for 100 shares). Use same-day New York clocks, HH:MM or HH:MM:SS. Other columns are ignored. Use a separate output directory for each run. Results there are replaced on rerun. The command reads local files only and needs no credentials.

## Quote input

Supply a single SPY-only CSV with this exact header. These illustrative values are synthetic.

```csv
timestamp,bid,ask,bid_size,ask_size
2025-04-07T14:06:00.300000001Z,495.95,495.97,300,200
2025-04-07T14:06:01.250Z,495.92,495.96,400,100
2025-04-07T14:09:00Z,495.01,495.03,100,300
2025-04-07T14:09:01Z,494.99,495.01,200,200
```

- Include every consolidated best bid and offer update, including size changes, covering the sampled windows. Use full two-sided states, USD per share and integer **shares** on each side. Keep raw unadjusted prices consistent with the ledger. A venue-only book, trades or OHLC bars cannot supply the NBBO. The file has no symbol or feed field, so provenance, units, completeness and quote-condition filtering must be verified upstream.
- Use ISO UTC timestamps with `T`, whole seconds and optional 1–9 fractional digits, ending in `Z` or `+00:00`. Preserve source precision. Rows must be in nondecreasing timestamp order. The command streams the quote file once. An invalid header, malformed timestamp, incorrect quote column count or reversal stops the run.
- For each scheduled entry and exit, convert New York time to UTC using that date's daylight-saving offset. HH:MM means HH:MM:00. Add one second for the base case or two seconds for stress, independently at each leg. These are additional hypothetical delays after the ledger times. For example, 10:06 ET on April 7, 2025 has base arrival 14:06:01 UTC and stress arrival 14:06:02 UTC.
- Take the latest update strictly **before** arrival, no more than one second old. The eligible window is [arrival − 1 s, arrival). This excludes the arrival second for whole-second data. A tie at the latest timestamp is ambiguous, even for identical values. Missing, stale, ambiguous, locked, crossed, nonfinite, nonpositive or malformed states and insufficient displayed size fail that leg. No search back for a more favorable state or forward for a replacement.
- Each model is a separate simulation. Buys require at least 100 displayed ask shares and pay ask plus $0.01 per share. Sells require at least 100 displayed bid shares and receive bid minus $0.01 per share. The full observed spread is reflected through these side-specific prices. Both scenarios use the same additional adverse impact and the study's `quant.sp_study.spy_cash` fees, based on the simulated sale. The original ledger's friction is not charged again.

## Reading results

`trades.csv` retains every scheduled row in input order with the six source fields. Each scenario records UTC arrival and selected quote times, leg status, the side-specific price before impact (`touch`), spread in USD per share and displayed shares on the consumed side for valid observations, impact-adjusted entry and exit, fees and net USD. A scenario only has P&L when both legs qualify. A missing fill has no assigned return. An unmatched exit leaves execution risk unresolved.

`summary.json` counts scheduled, matched and unmatched trades per model. Rejection counts refer to individual legs across both scenarios. The `matched_usd` totals for original `net`, `base_net` and `stress_net` use exactly the same rows within each model, requiring all four leg checks to pass. Empty totals are null. Missing observations may concentrate in fast markets, so partial coverage can bias these totals. Different models can have different matched samples.

## Optional historical data sources

- [IBKR historical ticks](https://www.interactivebrokers.com/docs/tws-api/doc/md/historical-ticks) documents the TWS API historical request. SPY is NYSE Arca listed (Network B). Verify historical access and consolidated coverage across venues under the applicable entitlements. A regular-hours request with size changes retained has the form `reqHistoricalTicks(..., 1000, 'BID_ASK', 1, False, ...)`. Its timestamps have one-second resolution. Multiple updates within a second can leave many legs ambiguous. Preserve those ties and check the returned size units.
- [Alpaca market data FAQ](https://docs.alpaca.markets/docs/market-data-faq) and [historical stock quotes](https://docs.alpaca.markets/reference/stockquotes-1) describe historical SIP access. On Basic, use `feed=sip` and an explicit end time at least 15 minutes in the past. IEX alone is a single venue. Include all pages. Quote sizes can be in round lots. Verify units and the applicable lot size for SPY on each date before converting to shares.

Neither source is queried by this command. Provider terms, coverage and entitlements can change.
