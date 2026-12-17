# Exploratory experiment 03 · Multi-market SPY forecast

## Scope

The price and gamma results for 2023–25 were already known when this experiment was designed. We have seen overlapping NQ paths. Freeze this specification before computing the combined strategy. It cannot qualify for trading on this history, even with a positive result. The goal is to identify what merits independent evaluation.

Use the [three-second snapshot archive](snapshots.md) for SPY, ES and NQ synchronized by the original common clock. Trading SPY, estimate the delayed one-minute price return every 90 seconds, 10:05 through 15:50 Eastern inclusive. Train on 2021–22 alone. Measure 2023–25 as one exploratory period with all 744 scheduled full days including cash days. No threshold search or model selection. Historical options and SPY minute context follow the [lagged options study](sp-gamma-protocol.md).

## Measurement clock

Take the latest triple on or before decision t within three seconds. Require continuous observations for five minutes with no gap above six seconds. Require all three prices to have changed within 30 seconds. Take lagged observations as of the earlier clock, with six seconds tolerance. All minute information and options repricing must be at least one minute old. Require previous and second previous full-session books and 20 complete sessions of minute history.

Scale by expected 60-second volatility in bp. Take equal parts mean squared log return over 20 preceding one-minute bars and the mean at that minute over the prior 20 complete sessions, square root and floor at 1 bp. Use this same scale for displacement, recent moves and outcome. Fit four nested models on identical observations.

1. SPY returns over 3, 12 and 60 seconds, time, log volatility, data freshness, five-minute volume, distance from yesterday's extremes, reclaim and recent confirmed sweep/retest, round-strike context.
2. Add the current log ES to SPY ratio less its trailing five-minute median, recent ES and NQ returns, relative NQ leadership and price ages. The local basis removes the need to assume a particular fair value, interest rate or roll price.
3. Add raw open interest by strike from the lagged SPY book.
4. Add unsigned dollar gamma by strike from that book using the lagged five-minute snapshot, changes in concentration, wall displacement and nearby rejections. Keep call and put impacts distinct without assigning dealer signs.

For the round-strike, open interest and gamma controls, compute localized concentration and pull using a Gaussian kernel on distance in units of expected one-minute volatility. Normalize weights separately on each side. Interact local mass with the latest one-minute impulse and, for the two options variants, basis displacement. Compare the combined model to raw OI with the same controls. The gamma variant also includes wall motion, so the contrast measures that bundle.

## Estimation and simulation

Use one ridge per stage on standardized predictors (training moments only), clipping predictor z-scores at ±5 and training responses at ±4 expected moves. Penalize the sum of squared slopes by 0.01 relative to mean squared error. Restore bp predictions using decision-time volatility. No test outcome clipping. Compare paired normalized squared loss against the previous stage with 5,000 circular three-month calendar block draws, 95% intervals. Also report raw bp errors and the zero-return forecast. Overlap with other studies and multiple comparisons preclude confirmatory significance.

Simulate 100 SPY shares. First print at or after t+6 seconds and t+66 seconds, each within six seconds. Shift both targets by another three seconds for the delay test. Require predicted dollars to cover fees, two adverse cents round trip and one additional dollar. Use the [SPY cost assumptions](sp-protocol.md), and separately double per-fill friction. Cap at five attempts per day per model and stop after USD 100 realized daily loss. Missing entry or exit on a selected trade halts that day's simulation and blocks any positive conclusion. Never use future coverage as an entry condition. Report missing labels for forecast scoring. Edge cases, price staleness and snapshots that cannot show executable prices remain limitations.
