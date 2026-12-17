# Replay one SPY recording with Model 1

This command reads local files once and reconstructs the final recorded session as of the last completed minute. It does not connect to IBKR, update the model or place orders. The output describes a hypothetical 100-share policy for research. A selected action is not a recommendation.

## Run the replay

Install the research dependencies in the project environment. Use an existing [SPY recording](spy-ibkr.md) and the saved annual model for its final date. Pick a new output directory for each run.

```bash
python -m pip install ".[research]"
python -m quant.v1_watch bars.csv --model artifacts/model1/models/2026.json.gz \
  --chains data/spy-options-2026.csv.gz --out runs/last
```

The command prints JSON and saves the same text in `runs/last/summary.json`. Omit `--chains` to run only the chart expert. With local study data, substitute `data/spy-2026.csv.gz` for `bars.csv` to replay the last day in that ordered file. The historical date can be earlier than today. No training sample or recorded bars from the model's training dates are required.

- **Prices.** Supply CSV or CSV.gz with the header `timestamp,open,high,low,close,volume`. Timestamps such as `2026-11-24 10:56:00` are minute starts in New York local time. Include only completed XNYS regular-hours bars in strictly increasing order, with positive share volume in whole shares. Future or still-forming minutes, duplicate times and invalid prices fail the replay.
- **History.** Include at least 20 complete 390-minute sessions before the last date. Short sessions are excluded. A missing minute ends the usable prefix for that day. Six consecutive incomplete full-length dates reset the history. An incomplete final session can be replayed from its 09:30 start.
- **Model.** Use a fitted gzip JSON export for a [study](v1-protocol.md) evaluation year beginning in 2020. The model year must match the recording's final year and training must end in an earlier year.
- **Options.** Supply one ascending [historical chain archive](sp-chains.md) with the exact columns `date,expiry,right,strike,open_interest,iv,gamma`. A partial IBKR intraday snapshot is incompatible. The archive must contain full daily books to model the options context. The replay uses the preceding two scheduled full-session dates and the preceding session's close. It ignores same-day positions and never carries a stale book across a missing date. Missing inputs or insufficient contract coverage select the calibrated chart forecast. The [2026 sample](v1-chains.md) covers November only. The dates on historical files cannot establish when the records first became available.

## Read the result

`recording_end_et` is the closing boundary of the last supplied minute. `as_of_et` is the latest usable boundary. If `status` is `gap`, all calculations stop at `missing_start`. A short session, insufficient history or a prefix ending before 10:05 produces no forecast.

`latest.time` identifies the most recent two-minute decision clock from 10:05 through 15:45 ET. `latest.forecasts` lists both sides of Quick, Runner and Timed. Side 1 is long and −1 is short. `gross_r` is calibrated gross payoff in units of the price range `risk_per_share`. `expected_net_usd` deducts estimated round-trip costs on 100 shares. `options_context` explains which inputs were usable and `chain_asof` dates the latest book used.

`best_action` indexes the highest net forecast. `taken` and `reason` show what the policy did at that clock. Even the best estimate must reach USD 1 after costs. A prior attempt, the waiting period following an exit, eight attempts or a realized daily loss of at least USD 150 can prevent entry. The loss rule cannot cap a single loss.

`trades` contains only the day's hypothetical attempts. Entry is scheduled one minute after the decision. A 10:05 decision uses bars through the 10:04 minute. The 10:06 entry open is observable in this file only after that minute ends at 10:07. An attempt stays `pending` until the entry bar arrives, then `open` until the recording establishes an exit. Only `closed` trades contribute to `realized_net_usd`. No exit is invented at the end of the file or across a gap.
