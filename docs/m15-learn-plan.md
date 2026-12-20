# V15 · Which target should the first visit model learn?

Protocol set before V15 scoring. The same years shaped previous versions. This is exploratory research.

## Can apparent directional accuracy come from distance?

Use every stage 1 visit in the timing panel, including those that never produce an eligible confirmation. Let d be +1 approaching a high and −1 approaching a low. Define B as half the frozen excursion H rounded **up** to the next attainable quarter point. Let x = d × (visit price − pivot price). Set aside any visit already at or beyond either barrier, |x| ≥ B. Its first passage is already observable. Retain a later crossing, even if it precedes entry.

The reference forecast p₀ = (B + x)/(2B) gives the chance of reaching +B before −B in a fair continuous walk with no deadline. The legs have unequal lengths. At x = −0.5 and B = 2 a rejection is 62.5% likely by this reference. Fading wins 1.5 points or loses 2.5, for zero expected gross. A $3.72 fee would require a rejection rate above 81.1% in this example.

For the **bounded price target** q, use 1 or 0 when the first observed crossing through second s + 600 is in the incoming or opposite direction respectively. Use the first crossing whether or not the later confirmation could trigger a new order. If neither barrier was observed by then, use the first clean deadline price in place of the visit price in p₀ and clip to [0, 1]. An interruption without a crossing or a clean deadline leaves q unknown. A crossing remains informative even if subsequent execution is unpriceable. Under ideal continuous martingale assumptions with exact observation, stopping at the deadline preserves the reference mean. Tick jumps, overshoots, delayed observations and interruptions can break this reasoning. q measures bounded progress. It does not assign a binary outcome to a timeout.

For the **executable dollar target** estimate the gross on a committed order following d. Enter at the first mark at least six seconds after s. Exit on the first mark at or after the earlier of raw crossing time plus six seconds and s + 600. Follow the timing study's gap handling. Pay for a committed fill even if the crossing occurred at or before entry. A gap settlement enters at its observed price. Omit cancellations and unpriceable fills from estimation. The response is 5d × (exit − entry) in dollars for one MES. The opposite side earns its negative before fees. In evaluation a canceled order earns zero and an unknown outcome stays unknown.

## Two estimates at the same instant

Fit once per January from 2021 through 2026 using only prior session years beginning with 2020. Give each observation unit weight. Use no later confirmation information in predictors, no raw market direction and no regular grid. Mirror highs and lows in the incoming direction. Keep the feature list and penalties fixed regardless of participation.

Each model sees an intercept and eleven inputs, with each input clipped to [−4, 4].

* Initial position x/B, log₂(B/2), log₂(current A / pivot A), log₂(seconds since pivot / 600).
* Log₂(pullback size in pivot A / 4), log₂(return speed), twice return efficiency minus one, speed change and efficiency change in the [approach measurements](m12-swing.md).
* Sine and cosine of 2πs/86,400, where s counts session seconds from the previous 18:00 Eastern.

Fit the bounded target by fractional logistic regression with fixed offset logit(p₀). Minimize summed binary cross-entropy using q plus 400/2 times the sum of squared coefficients. Convert forecast p to a frictionless dollar estimate 10B × (p − p₀). A p above 0.5 favors a break by majority. A p above p₀ favors following the approach on this idealized payoff.

Fit the executable target by minimizing summed squared dollar error plus 1,600 times the sum of squared coefficients. The penalty retains the previous ridge specification. The logistic penalty uses one quarter of it because a Bernoulli observation contributes at most one quarter of unit curvature. Penalize both intercepts. Retain small forecasts and report any failure to clear costs.

For each forecast take the sign in the incoming frame and multiply by d for the market side. Approve only if absolute gross exceeds $3.72 by more than $10⁻¹². Stress retains the ordinary predictions and approvals with twelve-second delays and a $6.22 charge. The direct model is primary. The separate chronological account handles position and capital constraints.

## Distinguish the label from the link

As a diagnostic, refit the same linear ridge on **identical** earlier rows with both targets known. Change only the response from 10B × (q − p₀) to realized gross. Compare squared error for predicting executable gross on matched held-out rows. No extra account trades either paired estimate.

Compare q error against p₀ across known bounded outcomes. Show binary accuracy and Brier scores separately among actual crossings through the deadline, with half-credit for ties. Resolving within ten minutes selects on the future. Also show gross and net performance of selecting a side by the majority forecast, by the estimated advantage and by the direct forecast on common opportunities and their approvals. Report ordinary and stressed costs, counts of timeouts, early crossings, interruptions and unknown outcomes. Include all evaluation years and 2025 onward, with 5,000 paired calendar-month resamples, seed 4017. These intervals hold fitted predictions fixed and cannot account for repeated research on this archive.
