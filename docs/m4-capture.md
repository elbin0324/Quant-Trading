# Optional MES and ES paper recorder

Use this recorder for prospective research on the difference between a dated ES trade and the displayed MES market. It collects the MES best bid and ask with sizes, and reported ES Last trades with size, for one common CME expiry. It has no order functions, historical backfill, automatic roll or reconnect. The [historical study](m4-run.md) runs independently. Tests use synthetic events and the pinned adapter without a socket. Connectivity, account compatibility and data entitlements remain unverified.

## Prepare a local paper session

1. From the project directory, use Python 3.11 or newer and install the optional adapter with `python -m pip install -e ".[ibkr]"`. The recorder requires `ib_async==3.1.0`. Use a recent TWS or IB Gateway that supports the configuration request. Synchronize the computer clock.
2. Independently verify **Paper Trading** in TWS or Gateway. Enable socket clients and **Read-Only API**, with connections restricted to localhost. Keep login details in that application. Paper and live ports can be reconfigured. The recorder restricts connections to `127.0.0.1` on 7497 (TWS) or 4002 (Gateway), requests read-only access and disables startup account, position, execution and order queries. It checks that all managed account identifiers are `DU` followed by digits, that the workstation reports Read-Only API enabled and that broker time is within two seconds of local time. No account identifier is written to the CSV.
3. Confirm [real-time API data rights](https://www.interactivebrokers.com/campus/ibkr-api-page/market-data-subscriptions/) for both CME futures on the paper login. Each requires a live market data line for status and a [tick-by-tick subscription](https://interactivebrokers.github.io/tws-api/tick_data.html). Display access in TWS alone may be insufficient. Keep the output private under your data agreements.
4. Choose the liquid quarterly month in TWS and compare both contracts. The recorder requires distinct contract IDs, the same exact unexpired date, CME USD futures, matching symbols and trading classes, a quarter-point tick and multipliers of 5 for MES and 50 for ES. It excludes the UTC expiry date. The same calendar month can have poor liquidity near a roll.

## Capture

Use a new filename in an existing private directory and an unused positive client ID (default 76). Replace the example March 2027 month and filename as appropriate. Add `--port 4002` for Gateway.

```sh
python -m quant.m4_capture --month 202703 --output data/mes-es-202703-01.csv
```

Stop with **Ctrl+C**. The recorder refuses existing paths. It starts writing events only once both streams show live status 1. A reported halt, frozen or delayed status, invalid price or size, locked or crossed quote, bad timestamp, clock reversal, disconnect or broker error stops capture. Routine farm notices are allowed. The timeout is 30 seconds without an accepted event on either required stream, including startup. Quiet periods can trigger it. Investigate interruptions and restart into a new file. Keep interrupted sessions separate and exclude incomplete windows. Each validated packet is flushed to disk, though abrupt termination can still leave partial output.

## Read the events

The following three rows are synthetic. Blank fields are inapplicable to that event.

```csv
received_utc,tick_utc,symbol,expiry,con_id,bid,ask,bid_size,ask_size,last,last_size
2026-01-20T15:02:03.123456Z,2026-01-20T15:02:03Z,MES,20260320,110,6015.25,6015.50,3,4,,
2026-01-20T15:02:03.123456Z,2026-01-20T15:02:03Z,ES,20260320,120,,,,,6015.50,2
2026-01-20T15:02:04.123456Z,2026-01-20T15:02:04Z,MES,20260320,110,6015.25,6015.75,3,4,,
```

- `received_utc` is the local TCP batch receipt time, formatted to microseconds. Preserve file order. All ticks in one batch share a timestamp. Within each symbol the adapter retains tick order. Across symbols the adapter iterates a set, so tied rows give no evidence of relative arrival order. Use a strictly later decision boundary when comparing them.
- `tick_utc` is the IBKR wire time in whole UTC seconds. Each symbol's timestamps must be nondecreasing. The adapter substitutes the receipt object when wire time is absent. The recorder rejects that fallback, ticks over three seconds old and ticks over one second ahead at receipt. Subsecond feed latency cannot be inferred from these two timestamps.
- `expiry` is the exact date in YYYYMMDD format and `con_id` is the IBKR instrument identifier. Prices use index points and sizes use contracts. MES includes size-only changes. ES excludes unreported, past-limit and non-Last events. Repeated events are retained. No observations are interpolated.
- A displayed quote can vanish before execution. The feed cannot establish queue position, deeper liquidity, a fill price or completeness of exchange events. Gaps under 30 seconds remain possible. Pairing ES trades with displayed MES quotes provides a diagnostic for the historical proxy. It does not validate execution or profitability.

Run `python -m quant.m4_quotes data/mes-es-202703-01.csv` offline for coverage and spread diagnostics. See [the run guide](m4-run.md) for interpretation.
