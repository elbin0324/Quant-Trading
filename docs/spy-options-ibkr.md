# Capture SPY option interest and model Greeks

Use this command to observe **selected SPY call and put listings** through a local IBKR paper login. It writes one CSV and a coverage audit, then disconnects. It has no order submission or account modification functions. Each capture is prospective. IBKR's current chain cannot recreate a historical snapshot.

## Before capture

1. Follow the [paper setup](spy-ibkr.md#before-connecting). Install the pinned extras with `python -m pip install -e ".[ibkr,research]"`. Use a synchronized clock and a private, local `data` directory.
2. Confirm the paper username has [real-time SPY and US options permissions](sp-options-data.md#prospective-data-through-ibkr-canada). Check Network B and OPRA coverage. [IBKR option Greeks](https://www.interactivebrokers.com/docs/tws-api/doc/md/option-greeks) require both the underlying and option market data. The collector does not purchase data subscriptions.
3. Sign in to **Paper Trading** in TWS or IB Gateway. Enable socket clients on localhost only and keep **Read-Only API** enabled. The collector checks read-only status and requires every managed account ID to match `DU` followed by digits. It accepts only `127.0.0.1` with paper TWS port `7497` or Gateway port `4002`. Check the paper indicator independently. The default client ID is `73`.
4. Choose explicit expiries and an inclusive strike band in USD. Start during the NYSE core session, allowing time for the batches to complete before the scheduled close. The XNYS calendar includes holidays and shortened sessions.

## Take a snapshot

Replace the example dates and strikes with listings available on the capture date. Use a fresh filename each time.

```sh
python -m quant.spy_options_ibkr --output data/spy-options.csv --expiry 2026-12-18 --expiry 2026-12-21 --strike-min 690 --strike-max 710
```

- Repeat `--expiry YYYY-MM-DD` for each expiration. The default horizon is 0 through 30 New York calendar days. `--max-days` narrows it. A value of 0 allows only today's expiry.
- The collector checks IBKR's [chain](https://www.interactivebrokers.com/docs/tws-api/doc/contracts/option-chains) and requests contract details separately for each specified expiry. It keeps standard 100-share USD contracts with SMART routing, trading class and root `SPY`, matching option symbols and underlying contract ID `756733`. A chain's combined strike list alone does not confirm a listing for a particular expiry.
- Narrow the band or expiry list if more than 200 contracts qualify. The default `--batch-size 16` allows 16 option subscriptions alongside one SPY stock line. Choose 1 to 20 to fit the [lines shared with TWS and other API clients](https://www.interactivebrokers.com/docs/market-data/market-data-lines).
- The collector spaces option subscription requests and cancellations by 0.1 second. It waits up to five seconds after starting each batch for open interest, implied volatility and gamma. The subscriptions use [streaming generic tick 101](https://www.interactivebrokers.com/docs/tws-api/doc/md/streaming-data) with both snapshot flags disabled. Data from different listings can arrive seconds or minutes apart.

## Inspect coverage before estimating a wall

Review `data/spy-options.audit.json` alongside `data/spy-options.csv`. Both paths must be new. The audit records the observation interval, spot timestamp, requested expiries and band, per-field counts, missing call or put counterparts, and per-contract data flags, error codes, receipt times and IBKR model underlying prices when available.

| Audit status | Interpretation |
| --- | --- |
| `all_selected_fields_received` | Every selected listing supplied all three fields and each observed strike had both rights. Other strikes or entire pairs may be absent from the broker's response. |
| `partial` | Check `contracts` and `missing_counterparts` for coverage gaps. Missing observations can change rankings. |
| `no_open_interest_data` | The files document an unusable observation for OI analysis. The command exits with status 1. |

An unavailable expiry, a stale or delayed underlying, loss of connectivity, a pacing error or a session ending during collection stops the snapshot. Delayed, frozen, halted or unverified option streams produce blank measurements and audit flags. An explicit zero count is preserved. Do not replace a blank with zero. Check that both files are present and the CSV row count matches `selected_contracts` before use. A failed disk write can leave a partial artifact.

## Field meanings

The exact CSV header is `asof,expiry,right,strike,open_interest,iv,gamma,spot`.

| Field | Meaning |
| --- | --- |
| `asof` | One UTC ISO 8601 timestamp assigned after the final batch. Treat this as the earliest time the assembled snapshot could have been used. |
| `expiry`, `right`, `strike` | Expiration date in `YYYY-MM-DD`, call `C` or put `P`, and strike in USD per share. |
| `open_interest` | Contracts, using IBKR tick 27 for calls or 28 for puts. The effective date is unknown. Receipt time does not establish the settlement date. |
| `iv` | IBKR model annualized implied volatility as a decimal. A value of `0.20` means 20%. |
| `gamma` | IBKR model change in per-share delta for a USD 1 underlying move. IV and gamma are blank if the model computation was received more than 60 seconds before `asof`. An unrelated quote update cannot refresh that time. |
| `spot` | One SPY last trade price in USD at snapshot completion. The underlying requires confirmed live data and a trade timestamp within 30 seconds. Individual option models may use earlier underlying prices. |

For comparisons, hold the expiry and strike set fixed and check paired coverage. A large strike in this band may rank differently on a wider chain. Open interest generally reflects earlier settlement activity and reveals neither the dealer's side nor intraday opening trades. Model gamma can move with spot, volatility and time even when OI stays fixed. See [options data limitations](sp-options-data.md) and the [gamma study protocol](sp-gamma-protocol.md).

Run `python -m unittest tests.test_spy_options_ibkr` for offline checks. The tests simulate subscriptions and pass synthetic option ticks through the installed library without opening a socket.
