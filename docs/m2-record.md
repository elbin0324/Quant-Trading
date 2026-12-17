# Model 2 • optional IBKR paper recorder

Use this recorder to collect **new ES and NQ last trades** for the [Model 2 study](m2-protocol.md). It writes a local CSV for the monitor. It has no order functions, credential inputs, historical downloads or automatic roll. Offline tests use synthetic events. Live connectivity and data rights remain unverified.

## Before connecting

1. Install the pinned adapter with `python -m pip install -e ".[ibkr]"` from the project root. Use Python 3.11 or later and a recent TWS or IB Gateway supporting `ib_async==3.1.0` and the API configuration request. Synchronize the computer clock.
2. Confirm **Paper Trading** in TWS or Gateway. Keep sign-in details there. Enable socket clients and **Read-Only API**, and restrict connections to localhost. The recorder uses `127.0.0.1` and accepts paper ports `7497` for TWS or `4002` for Gateway. Port numbers are configurable, so verify the paper indicator independently. Startup requires only `DU` account IDs followed by digits, the read-only flag reported by the workstation, and broker time within two seconds of local time. Other account formats fail this check.
3. Confirm [real-time API entitlements](https://www.interactivebrokers.com/campus/ibkr-api-page/market-data-subscriptions/) on the paper login. Each requested future needs a streaming market data line for live status and a simultaneous [tick-by-tick Last subscription](https://interactivebrokers.github.io/tws-api/tick_data.html). This takes two tick-by-tick slots for ES and NQ, three with RTY. VIX needs separate live CBOE index data. Paper data sharing, API access and simultaneous subscription limits can differ from the quotes visible in TWS. Keep recordings private under the applicable data agreements.
4. Choose a liquid quarterly CME delivery month shared by ES, NQ and any RTY subscription. Confirm the contract independently in TWS. The recorder checks type, currency, venue, trading class, multiplier, tick size, exact delivery month and common expiration. It excludes the UTC expiration date. The VIX option requests the CBOE cash index. The five-column CSV omits contract IDs, so include the month in the filename.

## Record

Use an existing local output directory. The following example uses March 2027. Replace the month and filename for each capture.

```sh
python -m quant.m2_record --month 202703 --output data/m2-202703-01.csv
```

Add `--rty` or `--vix` for optional inputs. Use `--port 4002` for Gateway. The default client ID is 75. Use `--client-id` with another unused positive integer when needed. Start the monitor in another terminal on the same file with `--follow` after the header appears.

Stop with **Ctrl+C**. A broker error, disconnect, delayed or frozen status, reported halt, invalid required tick or clock reversal stops capture. Routine data-farm status notices are allowed. Live ES and NQ status must arrive within 30 seconds. A broker subscription error for an optional symbol also stops capture. Omit that flag on the next run if the entitlement is unavailable. After a failure, investigate the cause and restart the recorder and monitor with a **new filename**. The recorder refuses existing files and never reconnects or appends to an earlier run.

## Interpret the file

Synthetic rows illustrate both optional fields present and both missing.

```csv
timestamp,es,nq,rty,vix
2026-01-20T01:02:04Z,6021.25,21321.75,2000.1,17.89
2026-01-20T01:02:42Z,6021.50,21322.00,,
```

- Each UTC timestamp is the exclusive end of a one-second **local packet receipt** interval. The first row uses trades received at or after 01:02:03 and strictly before 01:02:04 UTC. A packet received exactly at 01:02:04 belongs in the next interval. Publication occurs after the boundary, with possible scheduling and disk delay. The recorder flushes each row immediately.
- Each row requires live status 1 and a new reported Last trade in **both** ES and NQ during that interval. The last eligible price in each stream wins. Equal prices can represent separate trades. Exchange timestamps have whole-second precision. At receipt, a required tick more than three seconds old or more than one second ahead stops the stream. A required trade that ages past three seconds by publication suppresses the row.
- The recorder skips missed boundaries and never fills empty seconds. Quiet overnight periods, trading breaks and outages can all create long gaps. Verified live status alone cannot establish that trades are still arriving. Monitor the file's latest timestamp.
- Optional fields retain a recent RTY trade for up to five seconds and a VIX Last observation for up to 30 seconds, measured from the source timestamp. An absent or stale optional observation leaves a blank. VIX relies on the latest IBKR last timestamp accompanying the index feed. It can remain blank if that field is unavailable.
- These marks are dated E-mini trade prices in index points. They provide no MES quotes, spreads, displayed depth or evidence of fills. The historical [Thinkorswim sample](m2-tape.md) uses a different feed, timing and roll convention. Treat paper observations as separate prospective research.
