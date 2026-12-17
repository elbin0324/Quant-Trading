# Model 1 · Replaying SPY exits on observed prices

This secondary check asks how the [minute study](v1-protocol.md) changes when the
entry price and sequence of exits come from [historical SPY snapshots](snapshots.md).
The archive covers 2021–25, with missing sessions and occasional gaps. Each record
is a sampled last price about three seconds apart. Prices between observations,
quoted spreads, queue position and available size are unknown. An observed crossing
can miss a prior reversal. Neither outcome establishes an executable fill.

## Run the check

From the repository root, use the research environment and a CSV containing the
completed trades of one fixed strategy. Replace `trades.csv` with that ledger's path.

```sh
.venv/bin/python -m quant.v1_snapshot trades.csv data/spy-seconds.csv --out artifacts/v1-snapshot
.venv/bin/python -m unittest tests.test_v1_snapshot
```

The CLI reads both input files and writes `summary.json` and `trades.csv` in the
output directory. The tests use synthetic observations. The equivalent Python
call is `summary, rows = quant.v1_snapshot.replay(ledger, source)`, where
`ledger` is a list of dictionaries and `source` is a `pathlib.Path` to the SPY CSV.

| Required ledger field | Meaning |
| --- | --- |
| `date`, `policy` | Eastern session date as YYYY-MM-DD and the selected policy name |
| `side` | +1 for long or −1 for short |
| `entry_at`, `horizon` | Whole minutes from 09:30 Eastern to scheduled entry and whole minutes from scheduled entry to expiry |
| `stop_cents`, `target_cents` | Positive whole cents from the observed entry, with a blank CSV field or Python `None` for each disabled order |
| `net` | Minute simulation's net dollars for that completed trade after costs |

## How a row is matched

1. Keep every decision in ledger order. Position limits, loss limits and subsequent
   entries remain fixed to the original ledger. The replay can produce overlapping
   positions if a revised exit happens later. It does not select or refit a model.
2. Use the first observation at or after the scheduled entry, up to six seconds
   late. Recenter the original bracket distances on this observed price, including
   fractional cents. Expiry stays on the scheduled clock even when entry is late.
3. Process each subsequent print in timestamp order through the first exit.
   Reject a gap above six seconds during exposure. Apply the
   [earlier SPY staleness rule](sp-protocol.md) at entry and throughout the hold.
   An unchanged last price for at least 60 seconds, measured from its first
   consecutive observation that day, disqualifies the path. A later change cannot
   repair it. Identical prices can also occur in a functioning feed.
4. At or through the stop, use the observed price, including any adverse jump.
   A target requires at least one cent of penetration and earns only its limit.
   At the first print at or after expiry, check both orders before the time exit.
   If that print is less than a cent past the target, classify the exit as timed
   and cap the price at the target. Ignore observations after the exit.
5. Apply `quant.sp_study.spy_cash` once to the two reference prices for 100 shares,
   including a cent per share per fill and the usual commission and sale reserves.

## Reading the files

`coverage` is the matched fraction of every completed ledger trade, including
2020 and 2026. `window_coverage` uses just the 2021–25 decisions, including dates
missing from the source. The summary reports both figures overall and by year.
`minute_net` and `snapshot_net` sum only the **same matched trades**. `difference`
is snapshot minus minute dollars. `unmatched_minute_net` shows the minute results
excluded from that comparison. Empty sums and undefined fractions are null.

`statuses` counts how each row was handled. `exits` counts matched exits by reason.

| Status | Meaning |
| --- | --- |
| `outside_window` | Scheduled date outside 2021–25 |
| `missing_date` | No observations on that date |
| `missing_entry` | No observation in the six-second entry window |
| `stale_entry`, `stale_hold` | Stale at the first observation or subsequently during exposure |
| `gap` | An interval above six seconds before or at the potential exit |
| `missing_exit` | Observations ended before an exit |
| `matched` | Full observed path to stop, target or time exit |

The row file retains every original minute net. Times are observed Eastern clock
times. `entry_price` and `exit_price` are pre-cost references. `exit_print` preserves
the observed price before any target cap. `max_gap_seconds` measures the longest
interval from entry through the exit or first failed interval. `max_flat_seconds`
includes any run already in progress at entry. No snapshot return is imputed for
an unmatched action.
