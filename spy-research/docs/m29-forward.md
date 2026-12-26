# V29 offline replay

Both commands use local files only. They have no broker connection, order submission or position management. Start in the project root with Python 3.11+, the research dependencies and a C++17 compiler available to the minute replay. The native research kernels compile in temporary folders under the package.

## Replay a settled minute

The following example uses the private archive and saved [V29](m29-lock.md) study results. Set `M29_TAPE` to your copy of the minute tape.

```sh
export M29_TAPE=data/m29/all.npz
python -m quant.m29.forward --tape "$M29_TAPE" --date 20250102 --as-of 10:55 \
  --annual artifacts/model29/history/annual.json \
  --peer-state artifacts/model29/validation/peer_state.json \
  --cboe data/m14cboe --snapshots data/m2
```

The time is the **Eastern minute end** through which the caller has settled observations. At 10:55 the last SPY bar starts at 10:54. Peer marks stop at 10:53:59. The simulation's earliest resulting fill would be at the 10:56 open. No intraday outcomes, fills or future bars enter the forecast.

The January 2, 2025 replay uses both annual weights and peer statistics through December 31, 2024. The 09:45 short vote lacked confirmation and 09:50 cleared neither side's costs. At 10:55 the long forecast was $0.121772/share against $0.091176/share estimated cost. Both policies proposed long. The separate funded simulation lost $108.61 on this first trade. Run `python -m unittest tests.test_m29_forward tests.test_m29_watch` with the variable above to compare all 74 decisions to saved logs. Without it, the archive check skips and synthetic tests still run.

- `ready` indicates a usable scoring clock. `reason` describes the primary decision. An interrupted current prefix disables further scoring. A calendar mismatch, malformed data or wrong snapshot is an error.
- `vote`, `primary` and `combined` use +1 long, −1 short, 0 abstain. The primary requires a qualifying vote now and on either preceding five-minute check. The combined policy also considers failed auctions, prioritizes the primary and vetoes auctions against a current qualifying vote.
- `exit_long` and `exit_short` show hypothetical reversal flags. Checks run 09:45–15:50 every five minutes. Entries end at 15:30. An occupied account, protective stop, session limits and 15:59 deadline are separate simulation constraints.
- Gross scores, risk and estimated round trips use USD/share. Fixed commissions, sale charges and one adverse cent per fill enter costs. For a $30,000 starting balance the model hurdle uses $75 planned risk and the auction hurdle uses $150. The funded study uses $150 per trade and $300 per day. The 90-minute forecast differs from the payoff of a position held until a reversal or deadline.

## Supply history and advance state

The NPZ uses the [tape builder](../quant/m28/tape.py) schema. Include the current day and 40 immediately preceding full XNYS sessions. Supply integer `dates` (YYYYMMDD), `bars` with shape days × 390 × 5 in unadjusted SPY open, high, low, close, volume order, Boolean `valid` and daily vectors `prev`, `prev5`, `sma20`, `sma50`, `sma200`, `premarket_high`, `premarket_low`. Compute daily prices from prior closes including early closes. Use the full 08:30–09:29 interval for premarket levels or NaN when incomplete. Pad unreleased minutes with NaN and false. Even if supplied, later prices and availability flags are discarded before scoring.

Supply the four Cboe history CSVs for VIX, VIX3M, VVIX and SKEW. Only previous closes up to seven calendar days old are used. Peer files named `YYYY-MM-DD.npy` contain seconds since the previous 18:00 Eastern, ES, NQ, RTY and VIX. Missing or stale evidence contributes zero, as do quarterly exclusion dates. Omitting `--snapshots` disables the peer evidence and can alter decisions and future calibration. `peer_status` reports mark availability. The adjustment can still be zero with incomplete windows or insufficient prior variation. File timestamps do not prove point-in-time publication.

After the full day settles, repeat the command with `--as-of 16:00 --save-next state-20250102.json` to produce a new state for the next full session. This separate step uses completed labels, refuses intraday or gapped updates and never overwrites a file. Use the same data source and lag assumptions. The prior snapshot must match the immediately preceding full session. If a day is missing, restore the observations and replay each full day in sequence. The December 18, 2026 state cannot be used directly for January 2027. Advance the remaining December sessions with the 2026 annual model before switching to the provisional 2027 weights in `history/next.json`.

## Observe a hypothetical protective stop

The separate observer receives an **already active** fixed price threshold. Save these synthetic events as `events.jsonl`.

```jsonl
{"event_at":"2025-01-02T10:56:00-05:00","received_at":"2025-01-02T10:56:00.100-05:00","bid":100.04,"ask":100.06}
{"event_at":"2025-01-02T10:56:01-05:00","received_at":"2025-01-02T10:56:01.100-05:00","last":99.98}
```

```sh
python -m quant.m29.watch events.jsonl --side long --stop 100.00 \
  --activated-at 2025-01-02T10:56:00-05:00
```

The reader stops at the first touch, here the second event. Quotes use the bid for a long and the ask for a short. A last-price record uses that print. Timestamps need UTC offsets, strictly increasing event times and nondecreasing receipt times before 15:59 on the same full session. Reject future, pre-activation, crossed, invalid or more than one-second-old observations. A gap over one second on either clock is flagged on the next event. There are no interpolated prices, timeouts during silence or assumed fills. This example adds no evidence of historical one-second coverage or actual broker stop behavior.
