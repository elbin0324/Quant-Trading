# Record MNQ quotes and run a paper simulation

The recorder reads one dated CME Micro E-mini Nasdaq-100 future from an IBKR paper session on the same machine. The simulator computes orders, fills and positions locally. Neither command sends orders or changes your brokerage account.

## Prepare the feed

1. Check [IBKR Canada access, data sharing, CME Level 1 and permitted use](markets.md). Confirm your paper login receives live MNQ data through the API. Keep the machine clock synchronized and store captures privately on local disk.
2. Use Python 3.11 or newer. From the project root, install the extra in your virtual environment with `python -m pip install -e ".[ibkr]"`. The pinned [ib_async 3.1.0](https://pypi.org/project/ib_async/3.1.0/) uses the API protocol in TWS or IB Gateway 10.51 or newer. Older protocol versions cannot connect.
3. Sign in to **Paper Trading** in TWS or IB Gateway. Keep credentials in that application. Enable socket clients, allow localhost only and keep **Read-Only API** enabled. Confirm the paper indicator and configured socket port. The recorder accepts `127.0.0.1` on port `7497` for TWS or `4002` for Gateway. Choose an unused positive client ID. The default is `71`.
4. Check the exact contract and trading hours in TWS. Use a quarterly month in `YYYYMM` format. The March 2027 examples below illustrate the syntax. Substitute your chosen unexpired month, verified session dates and fresh output paths.

Ports are configurable at IBKR. The recorder also checks that every account ID returned at connection consists of `DU` followed by digits. This conservative check may exclude other paper account formats. A port and account prefix alone cannot verify how the workstation was configured. The client requests read-only mode and disables initial account, position and order synchronization.

## Simulate from a live feed

Create `data/sessions.csv` using the [session example and CME calendar checks](markets.md#contract-and-schedule-checks). Include only verified intervals for this contract. The paper command starts its own recorder and creates a new run directory.

```sh
python -m quant paper --month 202703 --sessions data/sessions.csv --out runs/mnq-01 --strategy book --port 7497 --client-id 71
```

The runner reads completed lines from `runs/mnq-01/quotes.csv` and sends fresh quotes to the simulator in file order. The simulator applies your schedule. The report refreshes about every 15 seconds and once when the run stops. Press **Ctrl+C** or create an empty file named `runs/mnq-01/STOP` to stop. The runner closes its recorder and records the stop reason. An open simulated position can remain unresolved if there is no further executable quote.

The first quote must arrive within 45 seconds of launching the recorder. After that, five seconds without a fresh local receipt stops the run, including during a quiet market or scheduled break. Future or decreasing receipt times, malformed rows, a stalled partial row, a missing or truncated file and unexpected recorder exits also stop the run. Inspect the report and terminal diagnostics before starting a new run.

## Record for later replay

For a capture without simulation, create the parent folder `data` and choose a new filename. This example uses IB Gateway. Run just one recorder per instrument at a time.

```sh
python -m quant.ibkr --month 202703 --output data/mnq-202703-01.csv --port 4002 --client-id 71
```

Press **Ctrl+C** to finish. The recorder refuses to append or overwrite. Keep the printed local symbol and IBKR contract ID with your notes. Replay a completed file with the same verified schedule.

```sh
python -m quant replay data/mnq-202703-01.csv --sessions data/sessions.csv --out runs/replay-01 --strategy book
```

The standalone recorder checks the contract and feed. It does not apply the simulator's session file or roll to the next expiry. Start a separate file for each contract and each uninterrupted capture.

## What a row means

These example rows show a size change in one received packet.

```csv
timestamp,bid,ask,bid_size,ask_size
2026-12-17T15:30:00.123456Z,21000.25,21000.50,2,3
2026-12-17T15:30:00.123456Z,21000.25,21000.50,2,1
```

- `timestamp` is the local UTC receipt time of the TCP packet, written with six fractional digits. Several ticks can share it. Preserve their order and repeated timestamps. IBKR supplies whole-second source times separately. The recorder uses them for freshness and ordering checks. The CSV cannot measure exchange latency or distinguish arrival times within a packet.
- `bid` and `ask` are index points on the 0.25 grid. Sizes are positive whole contracts at the best displayed prices. Top-of-book data cannot establish queue priority, hidden liquidity or whether an order would have filled.
- The recorder flushes the header and each packet for a concurrent reader. A header alone indicates that qualification succeeded. Wait for data rows before using the file.

## Feed safeguards and retries

The recorder requires one matching CME USD `MNQ` future with a positive contract ID, the requested month, an unexpired calendar date, a USD 2 multiplier and a 0.25 minimum tick. Check the intraday last trading time independently.

One standard data subscription verifies [live data type 1](https://www.interactivebrokers.com/docs/tws-api/doc/md/delayed-data). Only the same contract's [tick-by-tick BidAsk subscription](https://www.interactivebrokers.com/docs/tws-api/doc/md/live-ticks) supplies rows, including size changes. The recorder drops ticks until IBKR confirms live status and requests no historical backfill.

| Symptom | What to check |
| --- | --- |
| Connection fails | Check the paper session, port, API version and client ID. Another application may already use that ID. |
| Empty file or subscription error | Verify the contract month, open hours, real-time CME entitlement, API acknowledgement and sharing with the paper login. Delayed and frozen feeds are rejected. |
| Stale or out-of-order tick | Verify clock synchronization, network health and machine load. The recorder rejects missing or decreasing IB times, times over one second ahead and ticks older than five seconds by default. |
| Capture stops | Check the terminal and IBKR logs for disconnects, feed errors, halts, locked or crossed quotes, invalid prices or sizes, or a full disk. Treat the file as a partial capture. |

For standalone capture, `--max-age` accepts 1 through 5 seconds and `--idle-timeout` accepts a positive value up to 300 seconds, defaulting to 30. The paper runner also enforces its own five-second check on the local timestamp. These are independent checks. No automatic reconnection or gap filling occurs. Wait at least 15 seconds between tick requests for the same instrument, then choose a new path.

Run `python -m unittest tests.test_ibkr tests.test_paper` to test locally without a broker. The optional integration test feeds packets to the installed library's event handler with network calls replaced. These tests do not establish your account permissions or validate a live connection.
