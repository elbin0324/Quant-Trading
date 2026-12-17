# Watch the SPY sweep and retest simulation

This local monitor reads a CSV of completed SPY minutes. It follows the [prior-session high and low rule](sp-protocol.md) and simulates 100 shares. It has no connection to a broker, cannot submit orders and does not read an options chain. It cannot verify fills, quote freshness, short availability or account eligibility.

## Review a recording

Install the research dependencies in the project environment and use a new output directory for each run.

```sh
python -m pip install -e ".[research]"
python -m quant.sp_monitor data/spy.csv --out runs/watch
```

The command prints JSON and saves the same report to `runs/watch/snapshot.json`. It processes the last date present in the recording, even if that date is in the past. The session's realized result covers only closed simulated trades on that date. The reference clock for freshness is the machine's current time.

The [IBKR paper recorder](spy-ibkr.md) supplies the expected CSV. Its header is `timestamp,open,high,low,close,volume`. Use ascending, unique New York minute starts in `YYYY-MM-DD HH:MM:SS` format, USD prices and volume in whole shares. A bar labeled 09:30 completes at 09:31 Eastern. The monitor rejects unfinished or future minutes. Keep the machine clock synchronized.

## Follow an active session

During core hours start the recorder in a separate terminal. After it publishes its initial file, run the monitor against that file.

```sh
python -m quant.sp_monitor data/spy.csv --out runs/watch-live --follow
```

The monitor checks the file each second, ignores a partial trailing line until the newline arrives and replaces `snapshot.json` atomically on changes in data, freshness or market status. A change to committed rows, truncation, file replacement or invalid data stops the monitor with an error. Restart on a verified recording with a new output directory.

Press **Ctrl+C** or create an empty file named `runs/watch-live/STOP` to stop this monitor. The recorder runs independently. Follow mode ends when the exchange closes, allowing up to 30 seconds for the final minute. If started outside the session it normally produces one closed-market report and exits. The XNYS calendar accounts for daylight saving, holidays and shortened sessions. Short days have no setups and do not replace a full day of history.

## Read the report

- **Data age.** `input.seconds_since_bar_end` measures age at `as_of_et`. During an active session, the next minute can arrive up to 30 seconds after it ends. Beyond that the input is `stale`. The monitor keeps watching and can recover on a contiguous update. `waiting` covers the first minute and its publication delay. `missing_close` flags a missing final bar after the grace period. `closed` reflects the exchange clock. Always check `session.date` because the latest recording may be historical.
- **History and gaps.** A setup requires 20 consecutive scheduled full days of 390 valid minutes before the observed day. The recorder's default of 30 prior trading days usually supplies enough. `insufficient_history` suppresses setups. A gap freezes the current day's calculations at the first missing minute. Later bars cannot fill an entry or exit across a gap.
- **Setups.** The long side watches the prior full day's low and the short side its high. Each side gets one breach attempt. The snapshot shows the sweep, the push's volume rank against the same minute on 20 prior days and any retest. Times label bar starts. Only a qualifying, nonconflicting confirmation has `selected` set to true.
- **Simulated trades.** `pending` means a signal passed but the entry bar has yet to complete. `holding` means the entry bar has completed but the exit bar has yet to complete. `closed` includes the study's reference opens, modeled fills, gross P&L, fees, adverse execution cost (`impact`), net P&L and maximum adverse excursion (`mae`) in USD. The watcher never invents a closing price on disconnection, a stale recording or a stop.

For example, a retest labeled 09:32 becomes observable at 09:33. The study waits through 09:33, uses the 09:34 open for entry and the 09:37 open for exit. The monitor can verify these opens only after the respective bars arrive, after 09:35 and 09:38. Stages describe the evidence in completed bars, so they lag any real trading activity.

Run `python -m unittest tests.test_sp_monitor` for synthetic checks of timing, cost accounting, data faults, stopping and the short-session calendar.
