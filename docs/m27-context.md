# V27 · What did the market look like when the account could act?

The [same calculation](../quant/m27_context.py) describes a first breach, a later response and the first actionable move of one planned risk unit on an open position. The range stays fixed. The nearby prices, candle, volume and peer measurements update. An entry has no access to a later response, review clock or fill. The [state builder](../quant/m27_state.py) adds the phase and, at a review, the observed position history.

For example, consider an approach to a high. The last minute opens one tick below the high, dips five ticks below it and ends two ticks above it. The candle has a four-tick lower wick, no upper wick and a seven-tick range. Its signed wick balance is 4/7. If the frozen band radius is two ticks and the latest released volume is four times its baseline, the wick and volume interaction is (4/7) × log₂(4) / (1 + 1) = 4/7. With ordinary baseline volume it is zero. With a missing bar it is also zero, and the volume flag turns off. The model can learn different values for those three cases. None of them establishes who bought or sold.

## References and clocks

The [V24 sweep](m24-events.md) and [V23 response](m23-events.md) supply a level, its original direction d (+1 at a high, −1 at a low), band radius B and planned stop distance R. Both B and R are in quarter-point ES ticks. Direction always refers to the original range, even if the account considers fading it. The market state is common to all prospective actions at that event. Its values are bounded to [−4, 4].

* The pre-open range covers 08:30 up to 09:30 Eastern. The opening range covers 09:30 up to 10:00. Each range becomes available on the first valid observation at or after its end. That observation cannot set the range. Both ranges can be active simultaneously. An interruption retires the earlier references. The [source archive](m2-tape.md) samples ES roughly every three seconds.
* The range estimate A is the trimmed mean true range of the prior 20 complete sampled ES minutes, with a two-tick floor. The lower and upper outliers are excluded once each. A at publication determines B. Current A scales the candle and the moving-average spread. The two simple moving averages use the last observed price strictly before each of the most recent 5 or 20 elapsed minute boundaries.
* The event selection keeps the earlier studies' collision priorities. A simultaneous breach has priority over a response. Other published range edges remain in the market description even if a competing signal lost the clock. Neither moving averages nor the additional edges generate separate orders.

## Twenty-four inputs

| Columns beginning with `x_` | What the decision can use |
|---|---|
| `open`, `age`, `depth`, `atr_shift` | Opening-range indicator, log₂(1 + minutes since publication / 30), d times the current displacement from the level in B units, and log₂(current A / publication A). |
| `rejections`, `dwell` | Log₂(1 + completed rejections since publication) and the observed share of the last five minutes inside the band, starting no earlier than publication. Weight each interval by elapsed seconds at the preceding observed price. Dwell is zero at publication. |
| `both_ranges`, `confluence` | Whether both frozen ranges are available. Count one for the other range if either edge lies inside the original band, and one for the moving averages if either lies inside. |
| `room_ahead`, `room_behind` | Distance from the current mark in each direction to the nearest reference outside the original band. Use the opposite edge of the original range, both edges of the other published range and both averages. Divide by R. A reference exactly at the current mark gives zero on both sides. Four means at least 4R or no observed reference. |
| `ma_spread`, `body`, `wick`, `efficiency` | d times the 5-minus-20-minute mean divided by A. Orient the trailing 60-second path by d. Measure its net move divided by A, lower minus upper wick divided by range, and net move divided by the total absolute movement. Floor the last two denominators at one tick. The initial price is the last sample at or before the one-minute lookback. |
| `volume_ok`, `surge`, `pressure` | Availability, log₂(latest completed volume / prior baseline) and d times the five-minute volume-weighted mean of each candle's body divided by its range, floored at one tick. |
| `peers_ok`, `peer_gap` | Require fresh NQ and RTY together. Translate each one-minute fractional move into ES points at the starting ES value. Take their mean, subtract the ES move over the same interval, orient by d and divide by current A in points. |
| `vix_ok`, `vix_easing` | Require a fresh five-minute window within cash hours. Use 100d × ln(starting VIX / ending VIX). |
| `wick_activity`, `pressure_progress`, `pressure_peer` | Use bounded components. Multiply wick balance by volume surge and divide by 1 + absolute depth. Multiply volume pressure separately by efficiency and by the peer gap. These terms let price progress, surrounding markets and location modify how the fit uses activity. |

A rejection requires separation at least 2B inside the level, a new test reaching within B of the level and a return to at least 2B inside. Reaching B beyond the level before that return cancels the rejection. Small fluctuations in and out of the band cannot rearm the count. At an upper level with B of two ticks, a path of −4, −2, −3, −2, −4 ticks records one rejection. A path of −4, −2, +2, −4 records none.

## External inputs and coverage

[Matched ES minute bars](m3-volume.md) enter two seconds after the minute ends. Their closes must be within 1.5 points of an ES snapshot strictly before the boundary and at most six seconds old. Require five consecutive matched minutes and at least ten matches in the 15 preceding the latest bar. The baseline averages those valid preceding minutes. Pressure is a candle and volume proxy. The source has no ES aggressor flags.

[Peer observations](m16-context.md) stop six seconds before the state clock. Each endpoint uses a capture at or before its requested time, at most ten seconds old. The last price change must be less than 30 seconds old for each future or 90 seconds for VIX. Missing values, excessive jumps or stale runs interrupt continuity. The lag is an assumption. Neither archive establishes the actual information arrival time. All unavailable external measurements contribute zero with the corresponding availability indicator off.

| Population | Rows | Matched volume | Both peers | VIX | Both ranges |
|---|---:|---:|---:|---:|---:|
| 2020 entry clocks | 841 | 784 | 837 | 0 | 491 |
| 2021–26 entry clocks | 6,544 | 5,620 | 6,538 | 2,595 | 3,813 |
| 2020 potential reviews | 1,603 | 1,481 | 1,598 | 0 | 942 |
| 2021–26 potential reviews | 12,404 | 10,557 | 12,401 | 5,215 | 7,111 |

Reviews count each actionable side and delay separately. They include hypothetical positions the account may never enter. Repeated observations at one timestamp do not supply independent evidence. The VIX series begins on July 24, 2023 and matched volume ends on July 31, 2026. Availability can therefore identify the period as well as market conditions.

VIX supplies volatility context. The [lagged SPY option maps](m6-levels.md) were excluded. Their open interest and implied volatility lack verified publication histories, only 17 dates in 2026 have a map, and changing the price used to revalue an older chain can move a gamma concentration even when positions are unchanged. Open interest cannot identify dealer exposure or its sign.

## Verification

The private history check rebuilt all 24 market inputs at **17,637 distinct observation times across 1,494 sessions**. At each time t, keep ES through t, blank peer data after t − 6 seconds and remove all external minute bars ending after t − 2 seconds. Recompute only the states requested at t. All 21,392 rows exactly matched a full-session calculation, including 18,984 rows where the full session contained a later potential review. The full-session calculation also matched the [saved states](../artifacts/model27/states.csv.gz) exactly. These checks establish consistency under the assumed clock. They cannot recover exchange updates between sampled marks or verify historical data revisions.

Run `python -m unittest tests.test_m27_context` for [synthetic checks](../tests/test_m27_context.py) of mirrored approaches, simultaneous levels, duplicate row indices, moving averages, observation gaps, rejection counts, release boundaries and missing external inputs. The interface accepts one session of ES and optional peer observations, with one request per state. In `context(day, raw, requests, data)`, the column `s` is the current market clock. For a review use its observed touch time, retaining the original range fields. Output order and indices match the requests.
