# How Model 2 recognizes support and resistance

The [price engine](../quant/m2_price.py) watches E-mini S&P 500 futures prices. A level test starts an observation period. A completed candle can identify a rejection, a failed break or a successful retest. Each still needs **two distinct advances past the candle** before it becomes a candidate. The [payoff model and risk controls](m2-protocol.md) can decline every candidate.

## Reading a setup

Suppose support is 5,000.00. The prior 20 candles give a volatility scale of 2.25 points and a half-point band. The preceding close is 5,001.00. Price dips to 4,999.50 and recovers to close at 5,000.75. The high of that rejection candle was 5,001.25.

1. The close is at least half a point above support. The engine now watches 5,001.50, one tick above that high.
2. At the next minute's first observation, price reaches 5,001.50. Another reading of 5,001.50 would leave the engine waiting.
3. Three seconds later, 5,001.75 confirms the advance. The proposed stop is 4,999.00, half a point below the probe. Planned risk is 2.75 points, or USD 13.75 on one micro contract. If no major level intervenes, the target is 5,007.25 and the holding limit is 12 minutes.
4. If the model accepts, execution still waits for an eligible later observation. The absolute levels remain fixed. The actual price difference to the stop can change during this delay.

This example is synthetic. It and the corresponding short case are in the [tests](../tests/test_m2_price.py).

## What is known when a test begins

The [clock](../quant/m2_sim.py) monitors each scheduled second. Only actual [observations](m2-tape.md) enter the price engine. Minute candles contain the first, highest, lowest and last captured ES prices in that minute. The first mark in a later minute closes the previous candle **before** contributing to the next one. The engine skips a segment's first partial minute if the first capture arrives more than nine seconds into it. After a gap over ten seconds, it starts over. The outer clock also resets after pauses, large jumps and extended flat runs.

Require 20 completed candles before testing a new level. True range spans the candle and previous close. The first candle uses its own open when no prior close exists. Remove the largest and smallest true ranges in the preceding 20, average the other 18 and floor at 0.50 points. Call this scale A. The band w is 20% of A rounded to the nearest quarter point, with a one-tick minimum. Nearest rounding uses ties to even.

| Reference | Construction in New York time |
| --- | --- |
| Evening opening high and low | 18:01 through 18:15 inclusive. Skip 18:00 because the display can retain a pre-break price. |
| Overnight high and low | 18:01 through 09:29, frozen at the 09:30 cash open |
| Cash opening high and low | 09:30 through 09:44, frozen at 09:45 |
| Rolling high and low | Highest and lowest captured prices of the preceding 20 minutes |
| Confirmed swing high and low | Latest pivot of each type, at most 45 minutes old. A high meets or exceeds both highs to its left and exceeds both to its right. Reverse for lows. Both right-hand candles must already be complete. |

The first three references require their entire windows in the current continuous segment. These are the major levels. Rolling and swing levels are secondary. Any reference can act as support or resistance. A prior close at least w above it defines support. A close at least w below it defines resistance. A candle must reach or pass the level to start a test.

Reject a simultaneous test in both directions. Otherwise, prefer major levels, then the smallest distance from the preceding close. Ties keep the first reference in construction order. The engine tracks one encounter at a time and freezes the level, direction, volatility scale, band and list of obstacles. A later rolling extreme cannot move the test.

## Rejection, failure and retest

These rules describe support. Reverse all directions for resistance. An encounter may last eight completed candles including the first touch.

| Observation | Interpretation and next step |
| --- | --- |
| Close at least w above support without any close at least w below it | A rejection arms a long. A wick through support is allowed. |
| Close at least w below support, then reclaim at least w above | A failed break arms a long. This remains possible after an accepted break. |
| Two consecutive closes at least w below support | Price has accepted the break. Wait for a later candle. |
| After acceptance, a later high is above the previous close and reaches at least support minus w. The candle closes at least w below support. | The former floor has held as resistance. This retest arms a short. |

Arming reserves the following minute for confirmation. Require one tick above the arming candle's high for a long or below its low for a short. Hold at or beyond that trigger for at least three seconds, then advance another tick or more past **both** the first crossing price and the immediately preceding mark. Falling back inside the trigger restarts the three-second test. A six-second gap is tolerated, a longer gap cancels the arm. A move to the wrong side of the tested level by w also cancels it. The arm expires at minute end. A confirmed setup suppresses new contacts for the rest of that minute and two more minutes.

## Invalidation and room

For rejection and failure, measure the worst observed excursion from contact through confirmation. For a retest, start with the retest candle. Include the level itself in both calculations. Place the stop 20% of A beyond that extreme, rounding the padding up to a whole tick. Widen the distance to at least 1.50 points. Skip if the resulting risk R exceeds the larger of two points and 3A. The outer clock also limits signal risk to USD 60.

Plan 2R of reward, capped one tick before the closest major level ahead of the signal and more than w from the tested level. Require at least 1.2R of room. Round 8 × (R / A)² to whole minutes and bound it between 8 and 30 minutes. Segment end can shorten the holding period. The [paired challenger](m2-pair.md) reuses these eligible candidates and changes the subsequent exit policy.

## What the 37 inputs measure

The fixed input order appears in [FEATURE_NAMES](../quant/m2_price.py). Positive directional measurements favor the indicated setup. The entry model sees the original orientation even when it evaluates a fade.

| Inputs | Meaning |
| --- | --- |
| Direction, pattern and source | Long or short, one flag per pattern, major and swing flags. Confluence counts other references within w, capped at three. |
| Market context | Cash session and first cash hour flags, log of A in ticks, R / A, planned reward / R and nearest distinct minor obstacle in R capped at three. |
| Test history | Fraction of eight candles used, penetration in A, fraction of observed marks outside by w or more, accepted break flag and current distance from the level in A. |
| Arming candle | Signed body, lower wick minus upper wick and close location within the candle, oriented to the setup. True range is measured in A. |
| Trend and compression | Price changes from the second and twentieth latest closes, distance from the 20-candle average of typical prices, net movement divided by total close-to-close travel, log ratio of five-minute to preceding 15-minute mean true ranges with a tick added to both. |
| Activity and confirmation | Fraction of changed within-minute observations in five candles, signed net candle bodies divided by total within-minute travel, move from the last close in A and elapsed fraction of the confirmation minute. |
| Other markets | NQ and RTY percentage changes from the second latest completed close, expressed in ES range units. VIX uses the opposite sign and percentage points of relative change. Each has a missing or stale flag. |

Unavailable peer moves are zero with their flag set. Both endpoints require a prior observed change within 30 seconds for NQ and RTY or 60 seconds for VIX. Optional data returning after a gap must first change. Extreme normalized moves are clipped at six in magnitude. These activity measures cannot establish volume, order flow, resting liquidity, bid-ask spreads or the sequence of trades between captures.

## Development check

Only 2020 was used to check candidate frequency before estimating payoffs. The raw engine averaged 77.6 candidates per available file when the trigger was a tick past the close, 53.2 when it was past the entire candle, and 32.3 after requiring the additional distinct advance. The final rule produced 7,333 candidates across the 227 source files, with a median of 33 per file. This check excluded the afternoon pause but preceded the calendar and additional clock safeguards. It measures setup frequency alone. These figures are neither trade counts nor performance estimates.

Run `python -m unittest tests.test_m2_price` from the repository root for the synthetic checks.
