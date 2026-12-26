# SPY chart inputs for Model 1

The [chart engine](../quant/v1_chart.py) returns 44 measurements per decision. The [protocol](v1-protocol.md) describes how the model uses them alongside options and how it evaluates trades. A sweep here describes observed prices around a level. Minute OHLCV cannot identify resting orders, stops, trading intent, aggressor side or the sequence of highs and lows within a candle.

## What the model can see

At minute `t` after 09:30 New York time, the last available close is `p = bars[t-1, C]`. The caller supplies a continuous regular-session prefix and the previous 20 complete sessions, oldest first. The model evaluates 171 boundaries from 10:05 to 15:45 at two-minute intervals.

At 10:05, for example, the model freezes the reference levels using information through the end of the 09:59 bar. It then checks how prices behaved in the five bars starting at 10:00 through 10:04. Every new decision repeats that calculation. Consecutive windows overlap, so several observations can describe the same event.

For prices, the signed distance in basis points is `10,000 × (p / level − 1)`. Positive values place the close above the reference. An overlay can recover that price with `p / (1 + distance / 10,000)`.

## Eight reference levels

| Inputs | Reference at the start of the five-minute window |
| --- | --- |
| `prior_high`, `prior_low` | High and low of the most recent complete session in the history |
| `or_high`, `or_low` | High and low of today's first 30 bars |
| `range_high`, `range_low` | High and low of the 20 bars immediately before the window |
| `pivot_high`, `pivot_low` | Most recent confirmed swing on each side since the open. Use the corresponding 20-bar extreme until one is available |

A swing high reaches or exceeds both highs to its left and exceeds both highs to its right. This selects the last equal high on a plateau. Reverse the comparisons for a swing low. Both confirming candles must finish before the window starts. `swing_bias` averages the signs of the change between the latest two confirmed highs and the latest two confirmed lows. A missing pair contributes zero.

`round_1` and `round_5` give signed distances to the nearest whole-dollar and five-dollar prices, rounding a tie upward. `room_up` and `room_down` measure positive distances in basis points of spot to the closest strictly higher and lower reference prices, respectively, including the next whole dollar on each side. Round prices do not participate in the candle tests.

## How a level behaves

The close just before the window assigns the approach side. A level below that close acts as support, a level above acts as resistance, and an exact tie has no direction. A former high can therefore become support. Only the first penetration by at least one cent per level in the five bars can initiate a sequence. A first penetration ending exactly on the level initiates neither branch.

The table describes support. Mirror every inequality and direction for resistance. A bullish event scores +1 and a bearish event scores −1. Duplicate levels cannot increase the score. Opposing directions for the same type of event cancel.

| Input | Candle test at support |
| --- | --- |
| `rejection` | Price touches the level without penetrating by a cent and the latest close is above it |
| `sweep` | The penetration candle opens at or above support, closes above it and all later closes stay above |
| `reclaim` | The penetration candle closes below support. A later candle closes back above it and all later closes stay above |
| `push` | After a sweep or reclaim, a later rising candle closes above the high of the reversal candle. No bar after the reversal undercuts the low from penetration through reversal |
| `retest` | After a push, the first later candle to touch or dip through that reversal high opens above it. Every close after the push remains above the high |
| `breakout` | The penetration candle and every later candle close below support. The sign is bearish |
| `break_retest` | During a sustained breakout, the first later touch of broken support opens below the level. The sign is bearish |
| `sweep_volume`, `break_volume` | Multiply the signed sweep or breakout by the largest same-minute volume rank among its qualifying penetration candles |

The reversal, push and retest require distinct candles. A candle that both invalidates the extreme and advances past the trigger suppresses the push. A breakout can qualify at the close of the penetration candle. Its retest always requires a later candle. These observations allow the model to compare continuation and reversal across the same decisions.

## Trend, range and participation

| Inputs | Definition |
| --- | --- |
| `session` | Elapsed minutes divided by 390 |
| `gap`, `intraday`, `body` | Change in basis points from the previous complete session's close to today's open, from today's open to spot, and from the latest bar's open to spot |
| `move1`, `move3`, `move8`, `move20` | Signed change in basis points from the close one, three, eight or twenty minutes earlier |
| `vwap`, `vwap_slope` | Signed distance to the session volume-weighted average of each bar's mean high, low and close, and the five-minute change of that average in basis points |
| `efficiency` | Eight-minute net change divided by the sum of absolute one-minute changes |
| `close_location`, `session_location` | Close within the five-minute or session-to-date range, scaled from −1 at the low to +1 at the high |
| `wick` | Latest candle's lower wick minus its upper wick, divided by its range |
| `span5`, `atr10` | Five-minute high minus low and ten-minute mean true range, both in basis points of spot |
| `compression` | Natural log of the five-minute mean true range divided by the preceding 20-minute mean |
| `volatility` | Median of the prior 20 daily ranges, each measured in basis points of its own closing price |
| `volume_rank` | Fraction of the 20 same-clock minute volumes below the latest volume plus half the fraction tied |
| `relative_volume` | Natural log of five-minute volume divided by the prior 20-session median for those same five minutes |
| `volume_surge` | Natural log of the latest minute's relative volume divided by the preceding four minutes' relative volume. Each period uses its own same-clock median |
| `pressure` | Volume-weighted average of the individual candles' signed close locations over the last five minutes |

True range includes the previous close in each bar's high–low interval. The chart floors mean true ranges and price-range denominators at one cent. The [bracket protocol](v1-protocol.md) separately defines its risk unit. Volume comparisons require finite positive volumes.

Run `.venv/bin/python -m unittest tests.test_v1_chart` from the project root. The [synthetic checks](../tests/test_v1_chart.py) include recomputing each decision from its own truncated prefix and mirroring reversal and breakout paths in both directions.
