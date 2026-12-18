# Moving stops without profit targets

## Protocol recorded before the comparison

Use every offer admitted by the [three-contract refit](m9-ladder.md) in the exported runner stream. Freeze its forecast, priority, direction, initial structural stop S, and delayed entry. Three whole MES enter together. Each is worth $5 per point. No leg has a profit target. Compare four prespecified policies without searching over activation distances, fees or account settings.

| Policy | Contract instructions |
| --- | --- |
| Runners | Keep the original protective stop on all three. |
| Lock | Once favorable movement reaches S, move each stop to entry plus modeled costs in the trade direction. Keep that stop fixed. |
| Trail | Arm at the same S move. Protect the greater of costs and the best favorable move so far minus S on all three. |
| Stagger | Assign one contract to each rule. |

Use only observed marks after entry. A favorable move is a rise for longs and a fall for shorts. Round the fee distance up to a quarter point. Protection starts at 0.75 point under normal costs of $3.72 per contract or 1.25 points under stress at $6.22. Stop orders wait three seconds for a fill, six under stress. Entry waits six or twelve seconds, respectively. Preserve the original 90-minute deadline, session cutoff and interruption rules. A delayed or interrupted stop can still lose money.

For each policy first apply the exits to every completed runner entry. Break the net change into improvement or deterioration on prior winners and losers. These entries are hypothetical. Then independently replay all eligible signals, releasing the position on its final fill. Retain the $240 position budget including fees, $300 plus realized session net, $20,000 account floor and interruption locks. No windows, cooldowns, quotas or count limits. Restart at $30,000 in 2021–23, 2024 and January 2025 through December 11, 2026. Include all scheduled dates. Distinguish drawdown on completed positions, actual leg settlements and observed open marks including fees. Reconcile account changes to fixed-entry effects plus new positions less dropped positions. Report 95% percentile intervals for mean daily changes from 5,000 paired whole-month resamples.

The screen and historical outcomes of the earlier experiments are already known. This follow-up cannot establish forward performance. ES observations are a proxy for MES execution. No account is approved for trading.

## Results

**Lock reduced recent drawdown and gave up $329.46 of net income.** Trail and Stagger gave up more. No policy made money in both development and validation under ordinary execution. The 268 eligible signals included many that could not enter because of capital or open positions. The original runner paths, dispatches and totals matched the earlier refit under both execution assumptions.

| Independent account | 2021–23 net | 2024 net | Recent positions | 2025–26 net | Recent combined stress net |
| --- | ---: | ---: | ---: | ---: | ---: |
| Runners | −2,742.81 | −190.35 | 90 | 5,805.60 | 5,662.65 |
| Lock | −3,278.97 | −355.35 | 96 | 5,476.14 | 3,420.42 |
| Trail | −2,367.54 | −122.85 | 100 | −1,299.75 | −3,235.29 |
| Stagger | −3,051.38 | −222.85 | 91 | 3,043.19 | 2,176.40 |

Recent ordinary results include 484 scheduled dates. The table below isolates changes on the original 90 runner entries, which included 24 winners and 66 losers. Each alternative kept those entries in its independent account and admitted additional positions. No prior loss deepened.

| Alternative | Losses saved | Gains added to winners | Gains surrendered | Fixed change | Net from added entries | Total change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lock | 2,463.75 | 0.00 | −3,180.00 | −716.25 | 386.79 | −329.46 |
| Trail | 4,710.00 | 855.00 | −12,960.00 | −7,395.00 | 289.65 | −7,105.35 |
| Stagger | 2,391.25 | 263.75 | −5,358.75 | −2,703.75 | −58.66 | −2,762.41 |

Lock turned six losses into gains and two winners into losses. Trail rescued eleven losers. Its largest cost was cutting short the winners that paid for the losses. The paired daily intervals below compare independent accounts to Runners. All include zero.

| Recent ordinary account | Settlement drawdown | Marked drawdown | Losses above plan | Net without best two dates | 95% daily net change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Runners | 2,170.17 | 2,421.33 | 31 | 1,076.49 | Reference |
| Lock | 1,626.42 | 1,990.08 | 23 | 529.53 | −5.51 to 3.72 |
| Trail | 3,491.46 | 3,517.80 | 23 | −3,426.36 | −34.39 to 1.38 |
| Stagger | 1,784.15 | 2,024.35 | 23 | −810.92 | −12.33 to 0.22 |

All four accounts had the same worst position of −$423.66. On the fixed entries the sum of declines from each position’s observed peak to its exit fell from $25,252.50 for Runners to $17,591.25 for Trail. Earlier exits also end peak measurement sooner. Smaller declines from observed peaks can therefore accompany lower realized profits.

The [output](../artifacts/model9/protect.json) includes every account and paired comparison. To reproduce, run `python -m tools.m9_protect` with the ladder exports and private ES tape. The protocol digest covers the text above the results heading with trailing whitespace removed. Run `python -m unittest tests.test_m9_protect` with research dependencies for synthetic long, short, delay, gap and deadline tests.
