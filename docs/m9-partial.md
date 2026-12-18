# Model 9 · Does taking half off help?

## Protocol before the two-contract replay

This follow-up uses the same historical sample as the [one-contract comparison](m9-bridge.md), whose results are known. Keep all 10,358 passing Model 8 forecasts, priorities and actual directions, including conflicts with the setup. Compare four ways to close **two whole MES contracts** with the [same initial stop S and 90-minute clock](m9-exits.md). No exit will be selected for trading or the primary study.

| Rule | First MES | Second MES |
| --- | --- | --- |
| Both targets | Half the original B distance, rounded up to a tick | Same |
| Both runners | No profit target | Same |
| Split | Half B, rounded up | No target, keep initial stop |
| Split and tighten | Half B, rounded up | After the first target fills, move the stop to entry plus one contract's round-trip costs in the direction of profit |

The tightened stop is 0.75 point above a long entry or below a short entry, rising to 1.25 points under stress. If the market has already crossed it, trigger at the target fill. Preserve any earlier pending stop. A trigger still waits three seconds for execution, six under stress. The original cutoff, interruption and deadline rules remain. Both legs enter together at the first eligible mark after at least six seconds, twelve under stress. Charge $3.72 or $6.22 **per contract**. Assume no extra market impact for two MES.

Compare all four on the same original Model 8 fills. Also rerun each account independently with $30,000 at the start of 2021–23, 2024 and January 2025 through December 11, 2026. Reserve both stops and fees at entry. Allow up to $240 per position, $300 plus realized session net and no entries below $20,000. Release the account only after the last leg and the original five-minute cooldown. Keep the fresh contact and one-fill-per-window rules. Show the fixed effect and the change from different trades relative to two runners. Compare tightening directly with splitting. Include idle dates in paired whole-month 95% intervals for daily differences. Measure realized drawdown at actual leg settlements, combining simultaneous fills, and marked drawdown on both legs together. Check fees, stop overruns and session losses. These ES observations cannot establish executable MES quotes.

## No frequency limits

After the historical replay, the user removed the participation constraints. This separate protocol precedes that new run. Drop thresholds based on prior windows. Accept every Model 8 forecast with absolute gross above $3.72, including under stress, subject only to available capital, one position, interruptions and the existing loss budgets. No count cap, quota, cooldown, trading windows or requirement for a new contact. The next trigger can coincide with the last leg's exit. Sort by date and trigger, highest score, earliest contact and then alphabetical setup. End the day after a gap, cancellation or unresolved order. Keep the same exits, periods, costs and delays. For the fixed comparison use the unrestricted two-runner account's own entries, and for the tightening comparison use the unrestricted split account's entries. Report the historical accounts separately.

## Replay results

**Scaling out did not cover costs.** Removing the frequency restrictions admitted 14,450 Model 8 signals before accounting for open positions or capital. All 24 [unrestricted simulations](../artifacts/model9/partial-open.json) lost money. All eight development runs and all four recent stress runs fell below the $20,000 floor and stopped entering. The ordinary two-target account also suspended in the recent period. Similar losses near $10,000 often reflect this floor.

| No frequency limits | 2021–23 net | 2024 net | 2025–26 net | Recent stress net |
| --- | ---: | ---: | ---: | ---: |
| Both targets | −10,007.76 | −8,840.92 | −10,042.88 | −10,010.60 |
| Both runners | −10,014.50 | −7,021.10 | −2,380.46 | −10,002.88 |
| Split | −10,001.43 | −7,260.37 | −6,952.68 | −10,075.30 |
| Split and tighten | −10,038.29 | −7,809.50 | −5,168.45 | −10,122.69 |

The table below covers ordinary execution on the 484 recent dates. A partial exit means the two legs settled at different times. Overruns count positions whose net loss exceeded the initial plan.

| Exit | Positions | Most in a day | Partial exits | Gross | Fees and slippage | Realized / marked drawdown | Overruns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Both targets | 1,577 | 20 | 0 | 1,690.00 | 11,732.88 | 10,348.06 / 10,423.12 | 441 |
| Both runners | 1,284 | 13 | 0 | 7,172.50 | 9,552.96 | 6,800.42 / 7,220.42 | 489 |
| Split | 1,372 | 12 | 600 | 3,255.00 | 10,207.68 | 8,003.53 / 8,162.31 | 392 |
| Split and tighten | 1,505 | 14 | 672 | 6,028.75 | 11,197.20 | 6,554.25 / 6,686.69 | 429 |

On the 1,284 two-runner entries, both targets would have netted −$7,670.46. The unmodified split gave exactly the midpoint of those two payoffs, −$5,025.46. Enforcing the split account's own entry availability then cost $1,927.22.

**Moving the stop was no guarantee of breaking even.** Of 440 second legs exited by the tightened stop, 245 lost money after costs. Tightening reduced net by $1,485 on the 1,372 original split positions. It also displaced 39 entries and added 172. Those changes were worth +$3,269.23, producing an overall improvement of $1,784.23. The paired daily interval ran from −$2.61 to +$10.41. Under stress tightening cost $47.39 overall.

**One stale feed materially affected both split accounts.** On November 20, 2026 the two MES entered long at 7,136.75 at 07:07:34 Eastern, risking $74.94. The tape repeated 7,141.75 for 6,473 observations from 07:21:12. The first changed mark came at 12:50:27 at 7,030.50. The interruption rule closed both legs together for **−$1,069.94**. The 90-minute deadline passed without a usable mark. This is a simulation under missing data. The actual obtainable price is unknown.

### Historical reference with windows and cooldown

These [older participation rules](../artifacts/model9/partial.json) used 10,358 passing forecasts. All 24 accounts lost money and all eight development accounts suspended. The fixed column applies both contracts to all 754 original one-contract entries, ignoring budget and time conflicts.

| Exit | Recent fixed net | Independent net | Independent stress net | Realized drawdown |
| --- | ---: | ---: | ---: | ---: |
| Both targets | −4,844.76 | −5,591.90 | −6,101.90 | 7,492.28 |
| Both runners | +55.24 | −1,380.00 | −4,215.24 | 7,273.54 |
| Split | −2,394.76 | −3,784.88 | −5,617.44 | 7,370.98 |
| Split and tighten | −1,358.51 | −3,369.76 | −4,844.70 | 6,680.86 |

### Reproduce

Use the [Model 8 private inputs](m9-bridge.md#reproduce) and [two-leg replay](../tools/m9_partial.py). The historical protocol digest stops before “No frequency limits”. The second also includes that section. Both omit trailing whitespace. In the JSON, `drawdown` measures completed positions, `settlement_drawdown` includes the interim leg and `marked_drawdown` includes open positions. Compare with the separate [Model 9 entry screens](m9-open.md).

```sh
python -m unittest discover -s tests -p 'test_m9_partial.py'
python -m tools.m9_partial --open
python -m tools.m9_partial
```
