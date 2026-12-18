# Model 6C · One to three trades in a session

This research prototype targets opportunities throughout a full S&P futures session. Earlier studies already used these dates. This plan records the participation experiment before running it. Every position is simulated, with one MES valued using ES marks and USD 30,000 at the beginning of each study period. No brokerage connection.

## Two separate questions

1. Does the system take one to three trades on most days? Count completed positions on every scheduled full date, including excluded roll windows, missing files and days without a signal. Require one to three on average and on at least 80% of scheduled dates in **each** evaluation year. Require at most three entries on any date and no unresolved positions. Show the distribution of zero, one, two and three, and also report days with at least one eligible opportunity separately. The 80% minimum is a research choice to prevent a handful of busy days from concealing a low daily participation rate.
2. Is the result economically defensible? Require positive net after costs in development, validation, each of the last two years and across every final execution stress, no unresolved position, final closed-equity drawdown below $3,000 and positive lower 95% bounds on final daily net and improvement over the timing control. Reuse whole-month resampling. No live deployment is permitted by this study.

## Trading rule

Retain the six Model 6B plans, their triggers, stops, targets, delays, partial-candle inputs and interaction terms. Use the shared regression to rank setups by **gross return divided by planned risk**. One unit of risk is the planned maximum initial stop distance in points times $5. A cancelled submission scores zero. An unresolved position is excluded only from training. A positive relative score is not evidence that costs will be covered. Separately check the outcome when requiring a predicted move above the ordinary $3.72 cost.

Refit each January using observed history starting in 2020, ending before the preceding October. Score the preceding quarter with these same weights to initialize a history of scores. Keep separate thresholds for 18:00 to 09:30, 09:30 to 12:30 and 12:30 to session end, Eastern. The contract date changes at 18:00. A trigger belongs to the window containing its timestamp. These windows reserve capacity for all parts of the session. A window without a qualifying signal stays empty.

For each window, take the best score from each of the last 63 earlier dates with signals in that window, or the available history starting in the calibration quarter. A minimum of 20 prior observations is required. Use the 25th percentile of those earlier maxima, floored at zero. A score must strictly exceed this threshold. Freeze it for the whole session. Update only after the session ends. This targets about three quarters of each window's opportunities before interference from the other windows. The windows need not be independent.

The first affordable qualifying trigger wins each window. Resolve simultaneous triggers by higher score, earlier original contact and then plan order. Accept one fill per window, retain one position, clear old setups on entry and require a fresh contact after a five-minute cooldown. Keep the original risk limits of $120 per position, $300 plus realized session net and $20,000 minimum balance. Keep the lock for a gap, cancellation or unresolved position. No late quota, retroactive choice of the best trade, or minimum number of trades.

## Comparisons

Use 2021–23, 2024 and 2025 through December 11, 2026 with independent starting balances in each period. Test $3.72 ordinary costs, $6.22 higher costs, doubled execution delays and both changes. Include an ordinary clock-matched control that ranks the same opportunities by a deterministic pseudo-random number before applying the same historical maximum rule. Average across 32 predetermined seeds. This tests approximate timing and capacity, without exact trade matching. Run a separate ordinary-cost sensitivity check requiring the ranking estimate times initial risk to exceed the round-trip expense too. Preserve the primary result regardless of the comparisons.
