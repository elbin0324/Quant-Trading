# SPY minute bars from IBKR paper

This local recorder downloads completed regular-hours trade bars for the US-listed SPY ETF. It can append newly completed one-minute bars until the current session closes. It has no order submission or account modification functions.

## Before connecting

1. Review [Canadian account and data checks](sp-markets.md#canadian-account-and-market-data-checks). Confirm SPY historical and real-time API entitlements on the paper login. Check Network B coverage, any subscription sharing and your data-use agreement. Store captures privately on local disk.
2. Install the project extras with `python -m pip install -e ".[ibkr,research]"` in a Python 3.11+ environment. The pinned [ib_async 3.1.0](https://pypi.org/project/ib_async/3.1.0/) requires the protocol in TWS or IB Gateway 10.51 or newer. Synchronize the machine clock.
3. Sign in to **Paper Trading** in TWS or Gateway. Leave credentials in that application. Enable socket clients, restrict them to localhost and enable **Read-Only API**. Disable [sending US stock market data in lots](https://www.ibkrguides.com/traderworkstation/resources/images/api1.png). The recorder reads both API settings and stops if it cannot verify them. Compare a sample volume with TWS in shares before analysis.
4. Use `127.0.0.1` with paper TWS port `7497` or paper Gateway port `4002`. An unused positive client ID is required. The defaults are `7497` and `72`. The API must report only account IDs consisting of `DU` followed by digits. This excludes some paper account formats. Check the paper indicator independently because socket ports are configurable.

The recorder requires a single matching [SPY contract](https://www.interactivebrokers.com/docs/tws-api/contracts/stocks) with [IBKR contract ID 756733](https://www.interactivebrokers.ca/en/trading/products-exchanges.php), type `STK`, currency `USD`, routing exchange `SMART` and primary exchange `ARCA`.

## Record history

Create the local `data` directory first. Choose a fresh path for each capture.

```sh
python -m quant.spy_ibkr --output data/spy-history.csv --days 30
```

`--days` counts completed trading sessions, including scheduled short days. The default is 30, with a range of 1 to 2,520. A session qualifies ten seconds after its close. The download excludes an active session. History alone does not require an active live quote stream. The recorder requests historical data in chronological batches of up to five sessions and checks all requested minutes before creating the CSV.

## Follow today's session

Launch during the [NYSE core session](https://www.nyse.com/trade/hours-calendars). This example uses Gateway. Use port `7497` for TWS.

```sh
python -m quant.spy_ibkr --output data/spy.csv --days 30 --follow --port 4002
```

After the initial file is saved, start the signal monitor in another terminal using the same environment.

```sh
python -m quant.sp_monitor data/spy.csv --out runs/signal --follow
```

The recorder includes today's completed minutes, then requests the next bar about ten seconds after its end. Each accepted row is flushed immediately. It stops after the last scheduled minute or on **Ctrl+C**. New York daylight saving, holidays and short sessions come from the XNYS calendar. The signal study uses only full 390-minute sessions. Check official notices for exceptional closures.

Follow mode requires explicit [live status 1](https://www.interactivebrokers.com/docs/tws-api/doc/md/delayed-data) and a recent SPY last trade. It stops on delayed or frozen status, a reported halt, a stale trade, an IBKR error, disconnection or a new bar arriving over 30 seconds after its close. A computer clock differing from the broker by over three seconds at setup also stops capture. Keep any interrupted file separate. Resolve the cause and restart with a new filename. There is no automatic reconnection or gap filling.

## CSV interpretation

The following row is synthetic.

```csv
timestamp,open,high,low,close,volume
2026-11-25 09:30:00,602.30,602.50,602.05,602.3125,12034
```

- Timestamps are New York minute **starts**. The example bar closes at 09:31 Eastern. Its close is only observable after that point. IBKR epoch times are converted to Eastern wall time for this file.
- Prices are decimal USD per share, preserving sub-cent trades. Volume is a positive whole share count. The recorder applies no lot conversion.
- The recorder requests [one-minute TRADES](https://www.interactivebrokers.com/docs/tws-api/doc/md/historical-bars) with `useRTH=True`. IBKR adjusts these prices for splits and leaves dividend gaps. Its [trade filtering and later revisions](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations) can produce differences from a real-time tape or a later download.
- Each response must contain every scheduled minute in its requested window. Identical duplicates collapse to one row. Conflicting repeats, invalid OHLC values, gaps and unverified timestamps stop processing. A bar starting at the request's exclusive end is omitted because it may still be forming.

Run `python -m unittest tests.test_spy_ibkr` to exercise synthetic responses, including the reader used by the monitor. The tests make no brokerage connection.
