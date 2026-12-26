# Model 3 · Where does the idea fail?

The [exit planner](../quant/m3_exits.py) offers up to two ways to trade one signal. **Quick** asks for prompt movement. **Structure** gives price more time and room to test the zone. Both freeze the stop, target and maximum holding time before the simulated order. The two outcomes can be compared in research. They represent alternative actions for one MES contract.

## Same entry, two outcomes

Consider a synthetic long signal at 10:00:00 Eastern. ES has recovered to 5,000 after dipping to 4,997.50 through a support zone spanning 4,998–4,999. The trailing one-minute range estimate is two points. No other strong zone limits the target.

| At the signal | Quick | Structure |
| --- | ---: | ---: |
| Stop | 4,998.50 | 4,997.00 |
| Target | 5,002.00 | 5,006.00 |
| Exposure from the signal price, before costs | $7.50 | $15.00 |
| Time limit from entry | 2 minutes | 11 minutes |

At 10:00:06 both enter at 5,000.50. Price touches 5,002 at 10:00:15. The quick target needs one more tick of confirmation. At 10:00:18 the sample reaches 5,003, so quick exits at its 5,002 limit. Structure stays long. At 10:00:36 ES reaches 4,997 and triggers the stop. The next sample three seconds later is 4,996.50.

| On this synthetic path | Quick | Structure |
| --- | ---: | ---: |
| Held | 12 seconds | 33 seconds |
| Best move from entry | 1.50 points | 2.50 points |
| Worst move from entry | 0.25 points | 4.00 points |
| Decline from best move to exit | 0 points | 6.50 points |
| Gross | $7.50 | −$20.00 |
| Net after $3.72 | **$3.78** | **−$23.72** |

The wider plan lost more than its initial $15 exposure. Half a point came from the worse entry and another half point from the delayed stop. The [worked test](../tests/test_m3_exits.py) includes all 14 observations. The example illustrates the accounting and says nothing about which plan usually wins.

## Choosing the prices

Freeze the [zone map](m3-levels.md) when the approach starts. Let A be the trimmed average true range of the 20 one-minute candles already complete then, floored at 0.50 points. Padding is 20% of A rounded **up** to a quarter point. At the signal, find the nearest facing edge of another zone scoring at least 3 ahead of the trade. This is the next obstacle. For rejection and retest signals, include the adverse extreme observed during the probe or retest. Apply the rules symmetrically for shorts.

| Trade idea | Quick stop | Structure stop |
| --- | --- | --- |
| Magnet, trading **toward** a zone | One A against the move | 1.5A against the move |
| Anticipate before contact, reject after a reclaim, break through a zone or retest after a break | One tick inside the edge facing the signal, at least 0.75A away | Beyond both the far edge and any supplied adverse extreme by the padding, at least one A away |

Round the stop distance up to a tick and widen it to at least 1.50 points. Discard a plan above 12 points. The planned distance R in points is worth $5 × R. The largest permitted exposure from the signal price is $60 before costs. Actual loss can exceed it.

- Quick aims for the larger of two points and 1.25R.
- Structure aims for 2R. For a magnet it aims for the facing edge of the destination zone.
- Cap both targets one tick before the next supplied obstacle. Magnet targets must also stay one tick short of the destination. Round reward D down to a tick. Discard the action if D is below 1.50 points. A target hit still requires a print at least one tick beyond it.

Set minutes to the nearest whole number to `(8 / π) × R × D / A²`. Bound quick to 2–5 minutes and structure to 8–20. A driftless Brownian path with variance rate σ² has expected time R × D / σ² to leave these two barriers. Its expected one-minute high-to-low range is σ × √(8 / π). Substitution gives the time scale. Real sampled prices, gaps and a trimmed ATR make this a sizing heuristic. Stops and targets may end the trade much earlier.

## Timing, costs and incomplete data

The incremental `Attempt` uses the [Model 2 execution clock](../quant/m2_sim.py). Observations are sampled ES prices, usually three seconds apart. Orders and cash flows are simulated. These data cannot establish MES bid, ask, queue position or the order of movements between samples.

1. Enter at the first observation at least six seconds after the decision. A delayed fill can cross either planned barrier. A stop can trigger at entry. A target cannot fill at that same timestamp.
2. After an observed stop touch or breach, exit at the first mark at least three seconds later. A recovery does not revoke the pending exit. The double-delay check uses 12 and six seconds respectively.
3. The time exit is scheduled from the actual entry and capped 20 seconds before the segment ends. A pending stop loses priority to an earlier time deadline. With no pending stop, a confirmed target takes priority on the time-exit observation. Credit only the target price.
4. A gap over ten seconds or an ES jump over 0.5% cancels a pending entry or closes an open trade at the returning mark. After 180 seconds without a change the engine waits for a changed mark and treats that return as a gap. No exit can cross a segment boundary. If the sample ends without an eligible exit, the open trade remains unresolved with no assigned payoff. A cancellation earns zero at zero cost.
5. Multiply the signed point change by $5. Subtract $1.22 plus one adverse $1.25 tick each way, a total round trip of $3.72.

## Reading a path

All excursion fields are retrospective. Keep them out of decision features. Prices are in ES points, dollars use one simulated MES, and absolute seconds run from the previous evening’s 18:00 Eastern open.

| Fields | Meaning |
| --- | --- |
| `entry_s`, `entry`, `entry_slip_pts` | Fill second, price and directional difference from the signal. Positive slippage means a worse entry. |
| `stop_trigger_s`, `exit_s`, `exit`, `reason`, `hold_s` | First stop trigger if any, final second, fill, reason and elapsed seconds from entry. |
| `mfe_pts`, `mae_pts`, `mfe_s`, `mae_s` | Favorable and adverse magnitudes from entry, both nonnegative, and elapsed seconds to the first occurrence of each extreme. Start at zero and include the exit fill. A target's confirming overshoot is excluded. |
| `giveback_pts` | Favorable excursion minus signed gross points at exit. A losing close includes the loss below entry as well as any earlier gain. |
| `post60_mfe_pts`, `post60_mae_pts`, `post300_mfe_pts`, `post300_mae_pts` | Additional favorable and adverse moves from the exit fill in the original trade direction over the following one and five minutes. Include observations strictly after exit through the endpoint. Missing, broken or truncated windows are null. |

Only the historical `path` function looks past exit for these final four fields. Incremental replay stops at the exit, with the same cash flows and in-trade diagnostics.

The [paired comparison](../quant/m3_analysis.py) holds selected entries fixed. It includes a pair only when both actions filled at the same price and second and both closed. The quick and structure columns apply a single plan to every matched entry. The chosen column uses the original choice for each entry. The final difference compares each choice with the opposite plan on that same entry. Changing holding times could change which subsequent signals were eligible.

Run `python -m unittest tests.test_m3_exits` with the research dependencies to verify the examples, accounting and comparison.
