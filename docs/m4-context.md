# Model 4 market context

`quant.m4_context.features` adds 69 measurements to a decision already identified
by the reaction detector. It does not select a level, create an entry, examine an exit
or estimate a payoff. The same calculation applies to either trade direction and
throughout the futures session, including overnight.

## Clock and inputs

The caller passes the six-column session array (seconds from 18:00 ET, ES, NQ,
RTY, VIX, ES volume increment), the decision index, proposed trade sign, frozen level
price, ATR in ES points, current and previous option maps, and first index after the
last detector reset. The module reads only `a[start:i+1]`. It assumes a screened
ES price series and a strictly increasing clock.

Each lookback ends at the signal, including the signal observation. The anchor
for a 15-second move is the last observation at or before the signal minus 15
seconds. A 10:00:00 signal with samples at 09:59:44 and 09:59:48 uses 09:59:44.
Volume belongs to the interval ending at each sample, so the anchor's own
increment is excluded. ES extrema and path length include the anchor price and
every subsequent sample. The detector normally has at least 20 completed
minutes. On shorter test prefixes the earliest post-reset ES price bounds the
available history.

Volatility and intermarket comparisons use a shared five-second grid ending at
the signal and extending back 15 minutes. Peer marks on this grid are unavailable
before reset or if their input row is over six seconds old at the grid point.
When the caller has already aligned another source to ES, the caller also controls
the original source's age limit. Prices can remain unchanged on a stale feed, so
the update checks below measure observed price changes, with no guarantee of
fresh exchange timestamps.

## ES path and activity

Each name in this table follows `ctx_es_`. Numeric suffixes denote **seconds**.
Directional values use the proposed trade sign, +1 for long and −1 for short.

| Fields | Interpretation |
| --- | --- |
| `move_15/60/300/900` | Signed net movement in ATR units. |
| `eff_15/60/300` | Signed net movement divided by total absolute movement. A monotonic path in the trade direction scores +1. |
| `position_300/900` | Signed close location within the window, −1 to +1, with zero at the high–low midpoint. |
| `compression_15/60/300` | Range divided by the next longer range, using 15/60, 60/300 and 300/900 seconds. A smaller ratio indicates a tighter recent range. |
| `accel_15` | Signed difference between the latest two successive 15-second moves, divided by ATR. |
| `break_300` | Signed distance in ATRs from the high for a long or low for a short between 300 and 15 seconds ago. Positive means price moved beyond that extreme. |
| `structure_300` | Signed displacement of the high–low midpoint between adjacent five-minute windows, divided by ATR. |
| `rv_60/300` | Square root of the sum of squared five-second moves, divided by ATR. |
| `rv_ratio` | Square root of the latest minute's squared-move sum divided by the preceding four minutes' average per minute. One squared ES tick is added to each term. |
| `jump_share`, `move_rate`, `turn_60` | Over the latest minute, the largest sample's share of squared movement, the fraction of samples with price changes, and the fraction of reversals between consecutive nonzero price changes. |

The 12 `ctx_vol_` fields use **sampled ES activity**. The snapshot source supplies
an activity proxy. Second bars can supply actual interval volume. Neither input
identifies the aggressor, spread, resting depth or cancellations. A price change
assigns its sign to the entire increment, which can contain many offsetting trades.

* `known_15`, `known` (60 seconds) and `known_300` require a positive total and
  every included increment in [0, 50000). Invalid windows produce zero. A missing
  observation 30 seconds ago still allows the 15-second calculation.
* `signed_15/60/300` sums volume times the trade-aligned sign of each price
  change and divides by total volume. Unchanged samples contribute only to the
  denominator.
* `pace_15/60` compares volume per elapsed second with the preceding disjoint
  interval, nominally 45 or 240 seconds. Ratios use observed anchor times, cap at
  20 and require positive comparison volume.
* `log_60` is log(1 + volume). `unchanged_60` and `burst_60` measure the shares
  at unchanged prices and in the largest single increment. `impact_60` is
  log(1 + 1000 × absolute path length in ATRs / volume). High activity with
  little movement can have several explanations, including opposing trades.

## NQ, RTY and VIX

The eight fields for each of `ctx_nq_` and `ctx_rty_` use a positive latest
quote with at least one differing positive quote over the previous 120 seconds.
`active` records that condition. `move_15/60/300` measures signed basis-point
changes. An unavailable endpoint produces zero.

The relationship estimates end **60 seconds before the decision** so the
recent impulse cannot change its own calibration. In the preceding 14 minutes,
each five-second price change requires both endpoints. At least 48 paired
changes and nonzero variation in both instruments are needed for `fit` to be
one. Let E and Q be ES and peer changes centered on paired observations.
Missing links are set to zero after centering to preserve clock spacing.

* `sync` is the contemporaneous correlation, the dot product of E and Q divided
  by the product of their Euclidean norms.
* `lead` uses that same denominator and a numerator of
  Σ(Q[t] E[t+1] − E[t] Q[t+1]). Positive values indicate stronger alignment
  with peer changes preceding ES by one grid step. Asynchronous updates can also
  generate this pattern. It is a descriptive statistic.
* `residual_60` subtracts the estimated slope times the latest one-minute peer
  move from the actual ES move, then applies trade sign and divides by ATR.
  The slope is (E · Q) / (Q · Q) in ES points per peer point. If the peer
  endpoint at 60 seconds is missing, the residual is zero even with a valid fit.

`ctx_vix_active` and `ctx_vix_level` require evidence of an update in the
preceding 180 seconds. `ctx_vix_move_60/300` requires the same evidence at each
historical endpoint. These changes use VIX index points, with falling VIX
positive for a long and rising VIX positive for a short.

## Published option maps

The 16 `ctx_opt_` fields consume the caller's current published five-minute map
and immediately preceding slot from `quant.m3_context.project`. That projection
reprices lagged SPY option positions and implied volatility using elapsed time
and observed spot, then maps strikes to ES using a recent basis estimate.
These changes describe a repriced prior book. Intraday position changes and
the direction of dealer hedging are unknown.

* `present` requires a finite nine-field map. `prev` requires both maps.
  Missing current maps yield zero throughout. Missing prior maps suppress
  differences and shifts.
* `call_dist` and `put_dist` give signed distances from the selected ES level
  to the projected walls in ATR units. Positive is ahead in the direction of
  the trade.
* `call_share` and `put_share` give the largest strike's share of each side's
  gross gamma. `expiry` is the fraction expiring today. `imbalance` is calls
  minus puts divided by gross gamma. `log_gamma` uses the natural log of
  gross gamma in millions of dollars per 1% move. Each has a corresponding
  field beginning with `d` for current minus prior.
* `call_shift` and `put_shift` use changes in the **original SPY strikes**
  multiplied by ten, aligned to the proposed trade and divided by ATR. A
  change in the ES–SPY basis alone therefore gives zero strike movement.

Run `python -m unittest -v tests.test_m4_context` to check reset and prefix
invariance, the common clock, missing feeds, path and activity arithmetic,
synthetic lead–lag relationships and map changes.
