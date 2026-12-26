# Model 4 · When a high win rate still loses money

The [conditional payoff model](../quant/m4_challenge.py) asks how often a similar
order gained or lost money **before costs**, then estimates the average size of
each outcome. It returns one expected net dollar amount for attempting one MES
contract. The model has one fixed specification. It does not select a trade or
choose a cutoff.

For example, suppose 60% of attempts gain $15, 30% lose $20, 5% close flat and
5% never fill. Expected gross profit is $3. Expected round-trip cost is
0.95 × $3.72, leaving **−$0.53 per attempt**. A majority of positive outcomes
can coexist with a losing forecast. These numbers illustrate the arithmetic.

## Which actions are comparable?

Fit each exit plan separately. Let R be the planned stop distance in points
times $5. R excludes costs. Divide each realized gross gain or loss magnitude
by **its own** R for training. Include delayed fills, gaps and losses greater
than R without clipping. Convert forecasts back with the **current** R and
subtract the expected cost in dollars. Dividing the final score by R could
favor a wider stop even for a larger expected loss, as in the
[Model 3 diagnostic](m3-diagnosis.md).

Within a plan, match exit geometry first, then whether the signal occurred
during cash hours, 09:30–16:00 Eastern. A value exactly at a bin boundary
belongs to the upper bin.

* For a bracket, divide the target distance from the signal mark by the stop
  distance. Split at 1.5, 1.75 and 2.
* For a timed exit, divide an estimated move over the available horizon by
  the stop distance. Split at 1 and 1.25. Use ATR × √(π × minutes / 8), where
  ATR is the trailing one-minute range estimate. Limit the planned horizon
  to the time left in the segment less six seconds for entry and 20 seconds
  for the exit buffer. This is a volatility proxy. Actual fill and exit times
  are unknown at the decision.

Three groups of comparisons refine these matches in the order shown.

| First split | Next split | Final split |
| --- | --- | --- |
| Long or short | Time of day, with boundaries at 02:00, 08:30, 09:30, 11:30, 14:00 and 16:00 Eastern | — |
| Rejection, break or retest | Side-aligned change from the 15th most recent completed minute close, split at −1 and +1 ATR | Last completed relative volume, grouped as zero or missing, positive below 1.5×, or at least 1.5× |
| Rejection, break or retest | Zero, one or at least two earlier tests | Penetration from the near edge of at least one ATR |

The first group lets the side effect reverse within the session. The second
allows trend and activity to have different associations after a break and a
reclaim. The third considers whether price cut deeply into a familiar area.
These are predetermined comparisons. No fitted tree chooses the splits.

## How much evidence does a match provide?

At each half-year boundary fit only resolved actions dated strictly earlier.
For each exit plan and date, give each occupied half-hour one vote. Divide
the vote equally among distinct signal seconds and then among any copies at
that second. Cap the whole session at 12 votes by proportionally reducing
all its weights. Multiply by 2 raised to the power −age in days / 365. This
limits the influence of crowded periods and gradually discounts older
regimes. Adjacent windows and alternate exits can still share price paths.

Within each group of comparisons, assign each prior action to its **longest
matching sequence** of splits. For a long cash-open trade, otherwise similar
long trades at noon inform the side estimate. The earlier long trades at the
open inform the closer match. No outcome enters both sets in that group.
Update from the broadest set to the closest, falling back to the last
available estimate if the next set is empty.

Start with a neutral gross forecast. The initial probabilities of cancellation,
flat fill, gain and loss are 0, 0, ½ and ½. Each sign initially has magnitude
one R. For each set, let N be its total weight, n the weight of one class
and p that class's incoming probability. The updated probability is
(n + 64p) / (N + 64). For each of the two nonzero signs let S be the weighted
sum of magnitudes in R and m its incoming mean. The updated mean is
(S + kpm) / (n + kp), using the same **incoming** p. Use k = 64 through the
cash-hours split and k = 128 for finer comparisons. This lets a small set
of close matches affect sign frequency more readily than average size.
The weights and smoothing constants are design choices. They do not count
independent trials or establish a probability of future profit.

For each group, the expected gross payoff is R × (probability of gain × mean
gain − probability of loss × mean loss). Deduct $3.72 times the probability
of any fill, including flat fills. Average the three net forecasts equally.
An entirely unseen plan receives −$3.72. Differences within a bin are lost,
and transferring a payoff ratio to a wider stop can amplify estimation error.

## Replay

Call `predict(panel, asofs, models)` with an empty dictionary for `models`.
Each ISO boundary receives a JSON-compatible set of fitted tables. Predictions
before the first boundary are missing. Unresolved outcomes still receive
forecasts. `score_many(model, panel)` needs only signal-time columns and
preserves row order and index. To check how probabilities and conditional
dollars combine across the three groups, use the following calculation.

```python
import numpy as np
from quant.m4_challenge import components

estimate = components(model, panel)
gross = estimate.p_gain * estimate.gain_usd - estimate.p_loss * estimate.loss_usd
np.testing.assert_allclose(estimate.score, gross - 3.72 * (1 - estimate.p_cancel))
```

Run `python -m unittest tests.test_m4_challenge` with the research dependencies.
The [synthetic checks](../tests/test_m4_challenge.py) cover chronology,
overlapping labels, unresolved outcomes, time-of-day reversals, large losses,
exit geometry and scoring from saved tables.
