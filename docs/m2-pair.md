# Following or fading an ES setup

The [paired path builder](../quant/m2_pair.py) asks whether the next move is more favorable in the direction of a confirmed setup or against it. Each candidate has **two separate simulated outcomes**. A portfolio can select at most one direction, or stay flat.

## Why test both directions

This challenger was introduced after the first 2022–23 development run. Both original models stayed flat under their cost tests. Removing the positive net forecast requirement from the linear model produced 809 simulated trades, with a gross loss of USD 341.25 before USD 3,009.48 of costs. Conservative target fills, delayed stop execution and the direction itself could all contribute. A negative result alone does not establish that trading the opposite side would have been profitable.

The paired model tests a longer holding period without a profit cap. It also allows cash-session and overnight estimates to differ. This comparison changes several decisions together, so it cannot establish the isolated value of any one change.

## Construct the two actions

1. Use the same [causal price setup](m2-price.md), confirmed timestamp, observed ES mark and 37 inputs for both paths. The original structure, room and risk checks have already run. The `follow` action takes the setup's direction and the `fade` action takes the opposite direction. Features always describe the original signal, including its direction and planned reward-to-risk ratio.
2. Multiply the original mark-to-stop distance by 1.5 and round **up** to a quarter point. Cap this distance at 12 points, or USD 60 for one MES. All original candidates already meet the USD 60 limit. Thus the follow stop can only stay in place or widen. Place the fade stop the same distance from the mark on the other side. This is a symmetric risk convention. The opposite stop has no independently validated chart level.
3. Set no profit target. Hold up to 45 minutes from the simulated entry, shortened when needed to schedule the time exit 20 seconds before the segment ends. An exit still requires an actual later observation.
4. Pass each direction independently to the [execution simulator](../quant/m2_sim.py). The ordinary paths wait six seconds for entry and three seconds after a stop trigger. The delay stress uses 12 and six seconds. Keep the original USD 3.72 round-trip assumption for each completed trade. Costs are applied separately to each hypothetical result. Only the selected trade enters portfolio accounting.

For example, a long signal at 5,000.00 with a 4,998.25 stop risks 1.75 points. Multiplying by 1.5 gives 2.625 points, rounded up to 2.75. The follow path has a stop at 4,997.25. The fade path is short with a stop at 5,002.75. Both start with planned exposure of USD 13.75. Prices can move during the delay. A gap, a late exit or slippage can produce a larger loss.

## Why one path cannot be negated

Suppose both actions enter at 5,000.00. ES falls to 4,997.00, then to 4,996.00 when the delayed long stop executes. The long loses USD 20 gross. If the short survives until a time exit at 4,990.00, it gains USD 50 gross. The two positions have different exit prices and times. The [synthetic replay test](../tests/test_m2_pair.py) checks this case.

The builder matches the signal timestamp and mark against the original [tape](m2-tape.md). It never requires future coverage to accept a candidate. Each path can be cancelled before entry, closed after a gap or left unresolved. For training, a cancellation contributes zero payoff. A pair with either outcome unresolved is omitted and counted. Trading decisions use only information available at the signal. An unresolved selected position remains visible in evaluation.

The [paired estimator](../quant/m2_twoside.py) uses the half-difference of the two risk-scaled gross outcomes to model direction and their mean to estimate the shared payoff. Its calibration uses earlier held-out years. A decision may only use one side's predicted payoff, with costs deducted. The rank-only and activity comparisons show the consequences of trading more often when the cost test would decline.

Run `python -m unittest tests.test_m2_pair` in the research environment for the path checks. The snapshots contain no MES order book or executable bid and ask. Both paths are hypothetical.
