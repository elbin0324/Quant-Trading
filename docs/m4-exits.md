# Model 4 · How much room does a reaction need?

[Model 3](m3-diagnosis.md) often put the profit target closer to entry than the stop. Some targets could no longer pay for the trade by the time the simulated order filled. Model 4 tests four ways to exit **one simulated MES contract** after a confirmed ES rejection, break or retest. A fixed target must offer enough room at the decision price for one winner to cover one loser after costs. The other two plans leave the upside open. None of these rules establishes that a trade has positive expected value.

## Same signal, different exits

Suppose ES probes 4,997.50 through a support zone at 4,998–4,999, then confirms a rejection at 5,000 at 10:00:00 Eastern. The trailing one-minute range estimate is two points. There is no strong obstacle ahead. All four long alternatives enter six seconds later at 5,000.50.

| Plan | Initial stop | Limit | Maximum hold | Planned loss including cost |
| --- | ---: | ---: | ---: | ---: |
| Scalp | 4,998.00 | 5,003.50 | 5 min | $13.72 |
| Structure | 4,995.50 | 5,009.00 | 26 min | $26.22 |
| Clock | 4,993.00 | None | 62 min | $38.72 |
| Runner | 4,993.00 | None | 62 min | $38.72 |

On this synthetic path the price touches each limit, then trades through it three seconds later. At 10:00:21 ES reaches 5,011, enough to activate the runner's trailing stop. Three seconds later the high reaches 5,012, bringing that stop to 5,005. Price falls back to 5,005 at 10:00:30. The next mark is 5,004.25. The clock plan keeps its original stop, which triggers at 10:00:36.

| Alternative | Exit time | Fill | Held | Gross | Net |
| --- | --- | ---: | ---: | ---: | ---: |
| Scalp | 10:00:12 | 5,003.50 | 6 s | $15.00 | $11.28 |
| Structure | 10:00:18 | 5,009.00 | 12 s | $42.50 | $38.78 |
| Clock | 10:00:39 | 4,992.25 | 33 s | −$41.25 | −$44.97 |
| Runner | 10:00:33 | 5,004.25 | 27 s | $18.75 | $15.03 |

The clock loss exceeds the planned loss by $6.25. The entry moved half a point during the delay and the stop filled three quarters of a point below its trigger. These are alternative outcomes on a single entry. The [worked test](../tests/test_m4_exits.py) also runs the price path in reverse direction for a short.

## Decisions before entry

The [planner](../quant/m4_exits.py) uses the [reaction](../quant/m4_touch.py) and the level map frozen for that visit. All distances are in ES points. A is the trimmed average true range of the latest 20 completed one-minute bars at the visit, floored at 0.50. For a long, measure N down to the upper edge and F down to the lower edge or the adverse probe or retest extreme, whichever is farther. For a short, measure up and reverse the edges.

Round each stop distance R up to the next quarter point. Omit any plan above its cap. Place the initial stop R against the trade from the decision price. The modeled loss at that stop is $5 × R plus $3.72. On a $30,000 account the largest planned loss is $103.72, roughly 0.35%. Fills can produce larger losses.

| Plan | Take the largest value for R | Cap | Profit objective | Hold range |
| --- | --- | ---: | --- | --- |
| Scalp | 2, A, N + 0.25 | 10 | 1.5R subject to room and cost | 5–10 min |
| Structure | 3.5, 2.25A, F + 0.35A | 15 | 2R subject to room and cost | 20–45 min |
| Clock | 5, 3.5A, F + 0.5A | 20 | Time exit with protective stop | 60–120 min |
| Runner | Same as clock | 20 | Time exit with trailing protection | 60–120 min |

**Room for a limit.** The round trip costs 0.744 points. To offset one full planned loss, the target distance D must satisfy `D − 0.744 ≥ R + 0.744`. Require at least 3.5 points, 1.25R and R + 1.488 points. Raise the desired objective to meet all three conditions and round up to a tick. Cap the result one tick before the facing edge of the next zone ahead scoring at least 5. If that leaves too little room, omit the plan. Keep the signal-time prices even if delayed entry consumes all the potential gain.

For example, a strong zone beginning at 5,006.25 would reduce the structure target above to 5,006. This still leaves a $26.28 net gain from 5,000 against a $26.22 planned loss. Move the zone edge one tick closer and the structure plan drops out. A qualifying options wall can limit a target the same way as another strong level. Clock and runner may continue through the level or reverse there. They have no profit limit.

**Holding time.** Round `(8 / π) × R × D / A²` to whole minutes, then clamp to the plan's range. Use D = 2R solely for the timing calculation on clock and runner. The [driftless barrier approximation](m3-exits.md#choosing-the-prices) provides a time scale. It does not predict which side will win.

**Trailing protection.** Activate after the first observed favorable move from actual entry of at least 1.5R rounded up to a tick. For a long, raise the stop to the highest sampled price since entry minus R whenever this improves protection. Reverse for a short. The new stop applies from the next observation. A triggered stop cannot be revoked or moved.

## Execution and missing observations

The simulator consumes fresh marks only. Seconds count from 18:00 Eastern on the preceding evening. The session calendar is applied by the caller. The execution segments end at 16:15 and 17:00 Eastern, with trading resuming at 16:30 between them. Suppress decisions with less than 90 seconds left in the segment. The [data notes](m4-data.md#what-the-data-can-verify-about-execution) explain the proxy prices and assumed expenses.

1. Enter at the first observation at least six seconds after the decision. A stop can trigger at entry. A target requires a later observation at least one tick through it. Credit only the limit.
2. After a stop touch or breach, cancel the target and exit at the first mark at least three seconds later. The latency stress doubles the entry and stop delays to 12 and six seconds.
3. The deadline is the earlier of entry plus the planned hold and 20 seconds before the segment ends. At or beyond the deadline, use the first observed mark. A confirmed target takes priority if still active. An earlier time deadline takes priority over a pending stop.
4. A gap over ten seconds or a move greater than 0.5% between marks cancels a pending entry or exits a position at the returning mark. An active profit limit caps any favorable overshoot. After 180 seconds without a price change, wait for a changed price and treat its return as a gap. No fill crosses a scheduled break. A canceled order earns zero at zero cost. An entered trade without an eligible closing mark stays unresolved with no assigned payoff.
5. Gross dollars equal the signed point change times $5. Deduct $1.22 in fees plus one $1.25 tick each way. The friction stress charges $6.22 total per completed trade without changing plan eligibility or prices.

`plans(event)` supplies only information available at the signal. `label(event, t, p)` evaluates alternatives together on validated, time-ordered session arrays. `Attempt(event | plan)` advances one observation at a time. Both report the stop in force at exit and the first stop trigger if any. Favorable and adverse excursions are nonnegative magnitudes measured from entry through the exit fill. They exclude the overshoot confirming a limit. Keep all these realized fields out of predictors.

Run `python -m unittest tests.test_m4_exits` with the research dependencies to check the example, tick rounding, timing, interruptions, stress assumptions and agreement between batch and incremental execution.
