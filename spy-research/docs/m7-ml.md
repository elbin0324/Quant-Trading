# Model 7 · Predicting the direction of a level reaction

The [forest](../quant/m7_ml.py) estimates the gross gain from going long one MES at the observed trigger. It shares information across sweeps, rejections, breaks and retests. The [symmetric exit rule](m7-exits.md) gives a short the same fill times and opposite gross. Both sides pay the same expense on a completed trade.

Let R be the barrier distance in ES points times $5. The training response y is realized long gross dollars divided by R. A cancellation contributes zero and an unresolved trade has no training response. Keep the full magnitude of delayed and gap exits, including losses beyond one R. If the model predicts p, the estimated gross dollar gains are pR for a long and −pR for a short. A 0.06 estimate with a 12-point barrier means $3.60 gross for a long. That falls short of the ordinary $3.72 round trip. The [decision rule](m7-plan.md) handles costs, ranking, cash and the account limits.

## Two views of the same trade

| Trees | Response | Predictors | Conversion to long |
| --- | --- | --- | --- |
| 48 in the approach direction | d × y | Contact fields `x_*`, reaction fields `r_*` and common fields `z_*`. Drop the duplicate `x_side` and `x_direction`. | Multiply each prediction by d |
| 48 in the market direction | y | Market fields `m_*`, common fields `z_*` and eight contact measurements | Keep the prediction unchanged |

Here d is `z_d`, +1 for an approach from below and −1 for an approach from above. The first view can pool reactions to upward and downward moves. A positive forecast there favors continuing in the approach direction. The second view can use directional market information directly. Both see the trigger type, approach sign, clock and risk distance. The eight additional contact fields in the second view are `x_cash`, `x_strength`, `x_atr`, `x_prior_level`, `x_opening_level`, `x_value_level`, `x_wall_level` and `x_market_clock_range`.

## How each tree gets an estimate

Several triggers in one session can share most of their next 90 minutes. A random split by row could use nearly the same price path to choose a split and then estimate its payoff. Instead, each tree assigns **whole calendar months** of earlier session dates to two disjoint groups.

1. The caller supplies historical rows in session order, using the annual cutoff and training weights in the [plan](m7-plan.md). The fit needs at least two months. Feature names are sorted. Seed NumPy's default generator with 7007 at each fit. Process the approach trees first.
2. For each tree, shuffle the K distinct sorted training months. Use the first floor(K/2) months to discover splits. Draw the tree seed from [0, 2³¹). Grow a weighted squared-error regression tree to depth five at most. Consider eight random features per node, or all if fewer are available. Scikit-learn can inspect more if a valid split is unavailable. Each leaf must contain at least max(32, floor(discovery rows / 100)) rows and 1% of the discovery weight.
3. Discard the fitted means. Route the remaining months down that tree. Let W be their total weight. In each leaf, divide the sum of weight times response by the leaf's weight plus 0.01 W. The added weight has zero payoff. This halves an estimate supported by 1% of W and gives an empty leaf a value of zero.
4. Convert each tree's prediction to the long direction and average all 96 equally. Save the discovery months, seed, split features, cutoffs, child indices and new leaf estimates as JSON. Replay uses the same single-precision predictors and double-precision thresholds as the fitted trees.

The month split only separates the two jobs within each tree. Other trees can use the same month in either role. Dependence between months and shifts in volatility can still matter. For performance measurement use later dates outside the entire fit. The earlier studies already examined these calendar years.

## Verification

Run `python -m unittest tests.test_m7_ml` with the research dependencies. The synthetic tests rebuild split searches and leaf estimates separately, exercise an empty estimation leaf and an oversized loss, check both prediction directions, and verify row-independent replay after JSON serialization.
