# V20 · Which sessions could the recorder see?

Declare the first and last **Eastern session dates** before inspecting the tapes. A file starting Sunday evening belongs to Monday. An entirely absent date needs its own entry in the report. Removing that date or treating it as an observed no-trade session would distort trading frequency.

The [calendar and reader](../quant/m20_calendar.py) accept local [ES Last and MES BidAsk](m4-capture.md) files. The example below assumes a recording and a separately declared week. Use a new output filename in an existing private directory.

```sh
python -m tools.m20_replay --capture data/paper.csv --start 2027-01-04 --end 2027-01-08 --out runs/audit.json
```

The artificial example (`python -m tools.m20_replay --fixture`) covers January 14–16, 2026. The 14th has no recording. Each remaining date has just 2,200 completed seconds. None establishes what happened during a full session.

## Calendar and missing observations

The inclusive calendar uses the [same full CMES and XNYS sessions](m5-quality.md) as the historical research. It checks local date arithmetic. Verify holidays, instrument trading hours, the contract selection and the planned sample against independent records before drawing conclusions. The input dates alone cannot prove that the window was chosen prospectively. Both `calendar_verified` and `feed_verified` remain false.

| Status in `coverage.days` | Meaning |
|---|---|
| `closed` | Outside the full-session schedule, including weekends and shortened dates. Excluded from the simulated accounts. |
| `roll` | Scheduled date with the existing quarterly roll exclusion. It stays in the account calendar as a planned abstention. |
| `missing` | Eligible date with no completed in-session interval. The account receives an empty list and actual activity remains unknown. |
| `partial` | At least one completed interval, with a restart or a missing fresh observation for either instrument somewhere on the scheduled clock. |
| `complete` | A single segment supplies a fresh trade and quote at every scheduled boundary. Packets may still be lost within a second. |

`scheduled` includes roll dates. `eligible` excludes them. `coverage_complete` requires at least one eligible date and every eligible date classified complete. Even then, the first observed interval can be partial. The recorder has no independent sequence or heartbeat certifying every update. A quiet market and a connection failure can both produce silence.

The [V19 baseline](m19-account.md) remains conditional on supplied frames. An empty day produces no simulated entries and can appear as zero in that ledger. Never infer zero realized returns or zero missed opportunities from that entry. A missing required quote on committed exposure leaves the entire account unresolved. A gap before exposure can hide decisions, change later occupancy and prevent performance or attendance inference even with all recorded trades priced.

## Reading the two clocks

The [receipt convention](m19-stream.md) assigns the interval from second `s−1` inclusive to `s` exclusive to boundary `s`. Each day has 82,799 boundaries starting from 18:00 Eastern on the prior evening. The legacy afternoon pause removes 900 boundaries through June 25, 2021. Raw `es`, `mes`, `paired`, `observed_span` and `longest_paired_run` agree with V19 on supplied frames. The `scheduled_` counts also apply the session mask. For each instrument, subtract scheduled fresh seconds from `expected_seconds` to obtain `missing_` seconds.

* An `absent_` second has no recorded packet for that instrument. This count includes unsupplied portions of the expected session, discarded tails and restart gaps.
* A `stale_only_` second contains packets but none with an age of zero to two seconds at the boundary. The two counts together exhaust missing seconds. Stale packets remain available for auditing.
* `decision_window` gives a conservative envelope of possible decision times, starting at boundary 1,260 after first-minute exclusion and warmup. It ends 575 seconds after the last contact allowed by the 1,845-second runway. The normal last boundary is 81,530. These counts measure observation availability. The detector also needs uninterrupted history and an eligible swing.

## Segment and identity checks

Each file is validated independently with the [M4 reader](../quant/m4_quotes.py). The final receipt interval is discarded even when another file follows. Each source needs a completed session interval. Completed session dates outside the declared range, overlapping files and inconsistent mappings between contract IDs and dated instruments fail validation. Receipt order breaks ties within a file. Matching coarse timestamps cannot establish exchange order across the two contracts.

The day records list `segments` in time order with one-based input file numbers and inclusive first and last boundaries. `restart_gaps` lists the intervening empty boundaries. Same-session restarts require identical ES and MES IDs and expiry, with at least 12 empty seconds. This interrupts the ten-second history tolerance and covers the longest delayed entry. A missing pre-restart quote cannot be rescued by a later segment. No observations are carried across gaps. Use `sources` to inspect receipt bounds, contract IDs and discarded tail counts. The off-clock count can include tail packets outside trading hours.

Run `python -m unittest tests.test_m20_calendar` for synthetic checks of holidays, roll dates, missing files, legacy pauses, wire age, receipt ties, identity switches, restarts and parity with the original reader.

Prices use the recorder's inclusive range of 1,000 to 100,000 index points. Replay converts this to 4,000 through 400,000 quarter ticks and validates both quote sides, trades and discarded rows. Expiries must be quarterly dates in 2000–2099. The CSV cannot establish that IBKR verified the currency, multiplier, tick size or live status.

Each source's `watchdog_gaps` counts interruptions of at least 30 seconds per stream across the recorded timestamps. Each missing stream counts once until it returns. The file's first row starts the local check and its final row ends it. A nonzero count contradicts uninterrupted operation of the current recorder. Preserve those records for diagnosis. A zero count cannot establish feed health.

Replay retains frames and packets in memory for the entire declared window. Size the run for the capture volume. A longer study may require a streaming implementation that carries cash and unresolved positions across dates. Restarting the account on each file would change the comparison.
