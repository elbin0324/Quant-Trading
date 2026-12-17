# Model 4 · When does a level interaction become a decision?

The [detector](../quant/m4_touch.py) watches for **observed contact followed by a sustained reaction**. Every decision has one ES mark, a proposed direction and a frozen reference. An untouched approach produces no decision. A move that jumps completely over the band between observations also produces none. Only the [execution simulator](m4-exits.md) can turn a decision into a hypothetical fill.

## Walk through a resistance test

Suppose a previous high of 5,011 has strength 5. The typical one-minute true range, called A below, is one point. The frozen band extends from 5,010.75 to 5,011.25. At 10:00:00 Eastern the observed mark is 5,008.00. At 10:00:12 the first print in the band is 5,010.75. A quote reaches 5,011.00 three seconds later.

* If every observation from 10:00:18 through 10:00:36 is at 5,011.75 with quotes every three seconds, the first decision is a **long break** at 10:00:36. Price has spent 18 sampled seconds strictly above the band and ends half a point clear of it.
* If price instead holds at 5,010.25 across those same observations, the decision is a **short rejection**. A brief excursion to 5,011.50 before the retreat marks a sweep. If the long break had already qualified, a subsequent confirmed retreat marks a failed break.
* After the long break, a **long retest** needs a move to at least 5,012.25, an observed return inside the band and a new confirmed hold above it. A small pullback that stays above the band cannot qualify.

Mirror the prices for a support test. Whether the proposal can cover transaction costs is a separate question.

## What the sampler knows

Session second zero is 18:00 Eastern on the preceding calendar day. Use fresh observations within the conservative 18:00–16:15 and 16:30–17:00 segments. Restart after the scheduled break, an observation gap over ten seconds, a price jump exceeding 0.5% or 180 seconds without an ES change. Drop the first partial minute and require 20 complete minutes before publishing a map. Suppress decisions during 30 seconds of unchanged price or with fewer than 90 seconds left in the segment.

The first fresh observation in a new minute publishes the preceding completed candle. In the separate one-second feed, the sample ending at second s belongs to minute floor((s − 1) / 60), with decisions still time-stamped s. The [Model 3 aggregation rules](m3-protocol.md) compare external bars against sampled endpoints and fall back to the sampled path when needed. Current-minute highs, lows and activity use only observations received so far. An external high or low by itself cannot establish current contact.

The [level map](m3-levels.md) sets A to the mean of the last 20 complete minute true ranges after dropping one high and one low, floored at 0.50 points. A reference claims up to 0.2A on either side, rounded to a quarter point with at least one tick before clipping against stronger zones. Keep zones scoring **at least 4**. A nearby moving average or round number may contribute to a zone. Standalone weak references cannot start an episode.

* Prior full-session and cash highs, lows and closes and prior-week extremes have weight 5. Coincident full-session and cash levels share one vote. The [daily context](../quant/m4_market.py) supplies the prior cash volume mode and estimated 70% value-area edges at weight 4.5.
* The published options map supplies projected call and put concentrations at weight 5. Value-area and options references share the map's external family vote. The options projection itself uses an earlier book. See the [context description](m4-context.md).
* The sampler tracks each primary name and price from its first uninterrupted appearance above the cutoff. Contact freezes its then-current band, score, A, nearby references and completed-bar history, even if a projection or moving average later moves.

## Episode rules

1. On a price change into the band, scan back on the approach side to the most recent qualifying separation. It must occur **12–360 seconds earlier**, while that primary name and price were already eligible, with no intervening sampled price in or beyond the current band. Require clearance from the near edge of at least 1.50 points and at least 2A for scores of 4.5 or more, 2.5A otherwise.
2. Start a four-minute watch at contact. For either exit from the band, require **at least five successive observations over at least 18 seconds** strictly outside on the same side. Touching an edge restarts the hold. At confirmation the final extension from that edge must reach the larger of 0.50 points and 0.5A. Discard a first qualifying extension beyond the larger of 1.50 points and 1.75A to avoid chasing the move.
3. A confirmed return through the incoming edge qualifies for `reject` only if a sampled mark reached or passed the primary price. The proposed side opposes the approach. An excursion strictly through the far edge before any accepted break sets `sweep`. A confirmed hold beyond the far edge qualifies for `break` in the approach direction.
4. After acceptance, allow up to 12 more minutes for one secondary decision. A confirmed reversal becomes `reject` with `failed_break` set. A `retest` requires an extension on or after acceptance of at least the larger of 0.75 points and A, an observed return into the frozen band and a fresh confirmed hold beyond the far edge. A secondary decision ends the watch.
5. While a watch is active, or for eight minutes after a decision, suppress new contacts within the larger of one point and A of that area's primary. Distinct watches can overlap. The highest score wins a simultaneous decision, with earlier contact breaking ties. Internal acceptance remains observable even when another level wins the timestamp. Allow at most one output per observation.

At the decision mark, the next major obstacle is the nearest still-ahead edge of a different frozen zone scoring at least 5. The features also record the nearest zone ahead scoring at least 4 and whether price is already in another zone. The adverse swing is the deepest observed probe for rejections or the deepest pullback since the qualifying return for retests. A break leaves the swing empty.

## Reading the features

The detector supplies 93 numeric inputs. `direction` is +1 on an upward approach and −1 on a downward one. `side` is the proposed trade sign. The [replay](../quant/m4_replay.py) adds market and cross-asset context and attaches `x_` to predictor names in its analysis table.

| Group | What the values mean |
| --- | --- |
| Timing and path | Ages and `dwell` use seconds. Dwell sums intervals with both endpoints inside the band. `approach_speed` measures initial clearance in A per minute to contact. `penetration` and `retreat` measure maximum progress from the near edge and subsequent giveback in A. `extension` is the decision's clearance in A. |
| Pressure | Efficiency divides net movement by total absolute price movement. `approach_eff` follows the incoming direction from separation to contact. `reaction_eff` follows the proposed trade from contact to decision. `pressure_30` uses the trade sign and the last mark at or before 30 seconds ago. |
| Sampled activity | `approach_vol` and `reaction_vol` sign each increment by the price change in the corresponding direction and divide by total activity. Flat marks contribute only to the denominator. `reaction_pace` compares rates per second after and before contact, capped at 20. Missing increments or zero total activity clear the respective known flag. These quantities cannot identify aggressors. |
| Candles | `move_1`, `move_5` and `move_15` compare the mark with the first, fifth and fifteenth most recent closed minute, in trade-aligned A. Wick, body and range describe the latest closed and forming candles separately. Five-bar range, compression, overlap, close occupancy and path efficiency describe local congestion. |
| Volume | `vol_relative` compares the latest completed minute with its prior median. `vol_pace` scales the forming minute by elapsed fraction, floored at 15%. Both medians use up to 20 earlier completed bars and require ten known volumes. Ratios cap at 20. `vol_pressure` averages signed body divided by candle range over five bars, weighted by available volume. |
| Prior tests | The [historical reconstruction](../quant/m3_engine.py) considers up to 90 completed minutes available at contact. It counts sampled probes following a close at least A outside, with two more complete bars to measure recovery. This describes earlier visits to the same prices. A moving reference could have been elsewhere. |
| Obstacles and sources | `room` is major-obstacle clearance in points, `room_atr` in A. If none lies ahead, both are zero and `has_room` is zero. Source flags use all members. The event detail includes named levels, nearby rivals, prior probes, the first sampled contact and confirmation times. |

## Development check

To set sampling frequency, we checked counts and family mix on 26 spaced snapshot files from 2020–24, including five in 2024. The 2019 archive supplied earlier daily context. The check used no execution labels or returns. The first design produced many near-duplicate contacts. We raised the approach separation, lengthened confirmation and suppressed nearby repeat episodes.

The final rules produced 1,519 decisions, with a median of 57 per file and a range of 19–110. Of those, 660 occurred during 09:30–16:00 Eastern. There were 560 breaks, 179 retests and 780 rejections, including 190 sweeps and 194 failed breaks. Secondary reactions and nearby signals can share future price paths. Counts measure event coverage alone.

To repeat the count, take indices `[4::48]` from the sorted `data/m2/202[0-4]-??-??.npy` paths, before the full-session calendar filter. Use the main-feed inputs from `m4_replay.inputs` and daily references from `m4_market.prior_days` through December 31, 2024. Count the yielded decisions before applying exit eligibility or risk limits. Run `python -m unittest tests.test_m4_touch` for synthetic checks including prefix invariance, observed contact, direction symmetry, clock gaps and bar-end timestamps.
