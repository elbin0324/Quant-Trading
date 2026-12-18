# Model 9 · Would different exits have helped Model 8?

## Protocol recorded before replay

Use the [Model 8 reaction forecast](m8-results.md), which has already been studied on these dates. This diagnostic isolates exits from changes to signal detection, forecasting, direction and selection thresholds. It neither ranks the new Model 9 entry scenarios nor selects an exit for them. No fitting, tuning, order routing or trading approval follows from this comparison.

Keep all 95,535 published offers in scope. Reprice just the 10,358 that passed the original score screen. Keep the signed prediction even when it contradicts the setup. Match the contact, setup and decision time within each date to the original price band, volatility and observed trigger mark. Use the known tape only through that decision to set the planned distances. Compare the original and no-target controls against the [published accounts](m8-targets.md) in every period under both execution assumptions.

### Exit instructions

Use one simulated MES at $5 per ES index point. Round distances up to the next quarter point. **B** is the original six times the frozen one-minute volatility scale (ATR), limited to 6–20 points. **S** starts at the distance from the trigger mark to the more adverse of the band edge and the extreme observed between contact and trigger, plus the larger of half a point and half an ATR. Give it at least two ATRs and four points, subject to a 20-point maximum. Record how often the maximum truncates that distance. Apply the resulting widths from the eventual delayed entry. A move or peak is measured from that entry in the actual trade direction.

| Rule | Initial stop | Profit taking and time limit |
| --- | ---: | --- |
| `base` | B | Target B, 90 minutes |
| `stop` | S | Target B, 90 minutes |
| `uncap` | B | No target, 90 minutes |
| `runner` | S | No target, 90 minutes |
| `scalp` | S | Target B/2, 90 minutes |
| `trail` | S | After a gain of S, protect the larger of S/4 and peak minus S. No target, 90 minutes |
| `stall` | S | At the first observation at least 10 minutes in, exit if peak is below S/2 and the loss is at least S/4. Check only once. No target, 90 minutes |
| `quick` | S | Target B/2, 10 minutes |

The [execution code](../quant/m9_exit.py) uses irregular ES observations as a proxy for MES fills. Take the first eligible mark at least six seconds after the signal or three seconds after an exit trigger and charge $3.72 per round trip. Combined stress doubles both delays and raises the cost to $6.22. Retain the scheduled segment cutoff, interruption rules and original entry screen under stress. A gap or delay can turn a stop into a larger loss. These observations cannot establish executable prices between updates.

### Two questions for each exit

1. **What if only the exit changed?** Reprice every completed original trade at the identical entry, with its original side and cost. These entries can overlap under a different exit or exceed available budget. Report the payoff change on prior winners and losers, the counts crossing from win to loss and loss to win, and changes by original exit, setup and agreement with the conventional direction. Show both savings on losses and gains surrendered on winners. Also measure the stop change at both target settings (`stop` versus `base`, `runner` versus `uncap`), target removal at both stops, smaller targets versus `stop`, the trail and failed-progress check versus `runner`, and the shorter clock versus `scalp`. Use the same original entries for both legs.
2. **What could the account actually take?** Restart each account at $30,000 for 2021–23, 2024 and January 2025 through December 11, 2026. Preserve priority, one position, a fresh contact after a five-minute cooldown and one fill per time window. Reserve the initial stop loss plus fees before entry, limited to $120 per position and $300 plus realized session net. Suspend below $20,000. Compare the new account with the original and reconcile the difference to the fixed-entry change plus the net on added entries less the revised net on dropped entries. Show net, coverage, results without the two best dates, closed and observed intratrade drawdowns, worst losses and breaches of planned risk. Charge the full round trip at entry when marking open positions.

Include idle scheduled days. For both comparisons give 95% percentile intervals for mean daily changes from 5,000 paired resamples of whole calendar months, using the Model 8 seed. The intervals describe historical uncertainty without correcting for multiple comparisons. Count unresolved exposures separately and withhold any affected full comparison. All figures use USD after costs unless specified.

## Replay results

**All 48 independent accounts lost money after costs.** The combination of a tighter stop and no fixed profit target (`runner`) came close to breaking even in 2025–26. It earned $2,403.75 gross on 760 trades and spent $2,827.20 on execution, leaving **−$423.45**. Higher costs and slower fills increased the loss to **$1,667.23**. That same rule lost $6,143.23 in development under ordinary conditions.

The table gives net USD for ordinary execution and combined stress, in that order. The [full comparison](../artifacts/model9/bridge.json) includes annual results. All submitted orders resolved. Every account traded on 616 of 749 scheduled dates in development, 212 of 249 in validation and 386 of 484 in the recent period.

| Exit | 2021–23 | 2024 | 2025 through Dec 11, 2026 |
| --- | ---: | ---: | ---: |
| Original | −2,943.29 / −6,619.63 | −2,094.75 / −2,786.00 | −3,373.63 / −3,864.85 |
| Change stop only | −6,324.36 / −9,511.89 | −1,692.22 / −2,229.75 | −4,593.33 / −5,110.83 |
| Remove target only | −3,247.25 / −7,492.34 | −1,549.84 / −2,652.34 | −1,253.84 / −1,713.87 |
| Runner | −6,143.23 / −9,614.54 | −558.56 / −1,958.59 | −423.45 / −1,667.23 |
| Half target | −5,274.30 / −8,370.58 | −1,293.47 / −1,860.97 | −2,924.49 / −2,948.27 |
| Trail | −5,803.05 / −8,525.58 | −1,595.97 / −2,148.47 | −2,469.52 / −3,925.77 |
| Check progress | −5,474.48 / −9,515.73 | −631.06 / −1,959.84 | −857.20 / −1,774.73 |
| Half target, 10 min | −5,592.87 / −8,947.87 | −1,172.19 / −1,875.94 | −2,620.74 / −3,681.99 |

### Which gains did the new stop cost?

The stop based on the band and the observed extreme was tighter on **every original fill** under both delays. The 20-point cap never truncated that calculation on these fills. With the original target intact, the tighter stop cut the total cost of the 385 recent losses by $12,175. It also turned 145 of the 369 winners into losses, giving back $13,160. That left a $985 shortfall even before accounting for the next available trade.

Each row below reprices the same 754 ordinary Model 8 entries from 2025–26. The two dollar columns for prior wins and losses measure net changes across each group, including partial changes. The final column isolates the additional effect of the account taking different trades. Add it to the same-entry change to recover the independent account's improvement over Model 8.

| Exit | Wins to losses | Losses to wins | Change on prior wins | Change on prior losses | Same entries | Different entries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Change stop only | 145 | 0 | −13,160.00 | +12,175.00 | −985.00 | −234.70 |
| Remove target only | 47 | 0 | +2,896.25 | 0.00 | +2,896.25 | −776.46 |
| Runner | 184 | 0 | −8,773.75 | +12,175.00 | +3,401.25 | −451.07 |
| Half target | 116 | 89 | −18,317.50 | +19,268.75 | +951.25 | −502.11 |
| Trail | 113 | 111 | −16,585.00 | +17,880.00 | +1,295.00 | −390.89 |
| Check progress | 196 | 0 | −9,552.50 | +12,520.00 | +2,967.50 | −451.07 |
| Half target, 10 min | 137 | 123 | −20,646.25 | +21,706.25 | +1,060.00 | −307.11 |

The runner's $3,401.25 improvement left just **+$27.62** on the unchanged entries. Enforcing account rules dropped 30 original entries worth $453.40 at the new exits and added 36 worth only $2.33, reducing the balance by $451.07. The runner account lost $944.79 in 2025 and gained $521.34 in 2026. Excluding its two best dates leaves a $2,061.07 loss.

**The stop and target interacted.** Keeping the original stop and removing the target added $2,896.25. Tightening the stop once the target was gone added only another $505.00 on the same entries. Under stress that last change cost $175.00. Its ordinary effect ranged from −$3,051.25 in development to +$957.50 in validation.

### Did locking in gains help?

Compare each extra rule directly with the runner on those same 754 entries. A trailing stop turned **187 runner losses into wins** and just five wins into losses. It saved $11,197.50 on losing trades and added $1,118.75 to some winners. It also gave up $14,422.50 on other winners. Net fell by **$2,106.25**, or $2,497.50 on the 755 stressed entries. In the independent ordinary accounts, trailing nearly doubled the win rate from 24.2% to 48.4% and reduced drawdown, but cost $2,046.07.

The one-time progress check improved 35 outcomes and worsened 14, costing $433.75 in total. Shortening the half-target trade from 90 to ten minutes added $108.75 on the same ordinary entries, then cost $756.25 under stress. Neither comparison establishes a reliable gain.

### Which setups changed?

The following changes are for runner versus original on the same ordinary entries in each period. The sign reversed between development and recent history in every setup. No setup receives a special exit from this table.

| Original setup | Change 2021–23 | Change 2024 | Change 2025–26 | Recent entries | Recent runner net |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sweep | −1,468.75 | +883.75 | +1,868.75 | 188 | +504.39 |
| Rejection | −502.50 | +6.25 | +817.50 | 238 | −1,547.86 |
| Accepted break | −1,800.00 | +342.50 | +1,343.75 | 280 | +1,485.90 |
| Retest | +370.00 | +283.75 | −628.75 | 48 | −414.81 |

Among the same 754 recent entries, 530 took the opposite side from the conventional setup. Their runner net improved from −$3,655.35 to −$1,042.85. The remaining 224 went from +$281.72 to +$1,070.47. The [new direction rules](m9-plan.md) are a separate test.

### Did losses stay inside the plan?

Each row below uses the independent ordinary account in 2025–26. Drawdown is the largest decline from an earlier peak, first on completed trades and then including observed open-position values. Overruns count trades that lost more than the initial stop plus fees. The 95% interval is the change in net USD per scheduled date against Model 8.

| Exit | Trades | Closed / marked drawdown | Overruns | Worst trade | Daily change interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 754 | 4,227.69 / 4,327.24 | 150 | −129.97 | Reference |
| Change stop only | 764 | 5,062.66 / 5,138.94 | 290 | −128.72 | −7.52 to +2.49 |
| Remove target only | 747 | 3,154.03 / 3,253.08 | 164 | −129.97 | −2.48 to +11.56 |
| Runner | 760 | 3,589.09 / 3,665.43 | 309 | −128.72 | −2.06 to +14.29 |
| Half target | 767 | 3,763.46 / 3,783.46 | 232 | −128.72 | −4.63 to +6.49 |
| Trail | 766 | 3,015.24 / 3,158.96 | 205 | −128.72 | −4.04 to +7.83 |
| Check progress | 760 | 3,996.59 / 4,072.93 | 291 | −128.72 | −2.43 to +13.09 |
| Half target, 10 min | 767 | 3,428.16 / 3,435.63 | 155 | −128.72 | −3.44 to +6.56 |

Runner overruns totaled $1,530 beyond planned loss, compared with $790 for the original. One runner trade lost more than the $120 position cap. No recent ordinary account crossed the $300 session loss budget on recorded marks. The runner's interval for daily improvement under stress was −$4.71 to +$13.50. Every recent ordinary and stressed interval for improvement over Model 8 includes zero. The data offer insufficient evidence to replace the original exits or enable trading.

### Reproduce

Use the [original Model 8 release and private panels](m8-run.md), the corresponding `data/m2` ES tapes and the project research and archive dependencies. The [replay](../tools/m9_bridge.py) aligns every published offer to the decision-time context. It preserves the 6,244 conflicts among 10,358 passing forecasts. It checks each plan on a prefix ending at the trigger, then compares both control paths to [Model 8's implementation](../tools/m8_risk.py) at both delays. The six original ledgers and all twelve original and no-target summaries matched. These checks cannot validate the underlying tape.

```sh
python -m unittest discover -s tests -p 'test_m9_bridge.py'
python -m tools.m9_bridge --output artifacts/model9/bridge.json
```

In [bridge.json](../artifacts/model9/bridge.json), select the period and either `normal` or `both`. Each `methods` entry includes the account and its `fixed` breakdown. The `contrasts` section compares individual rule changes on original entries and independently routed accounts. The protocol digest covers the text above “Replay results” after stripping trailing whitespace. It identifies the text and cannot establish the date of the decision.
