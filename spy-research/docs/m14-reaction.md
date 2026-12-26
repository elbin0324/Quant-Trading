# V14 · When might a confirmed move continue?

The [main model](m14-plan.md) could select either direction. On its completed ordinary trades it always chose the same side as the model using market conditions alone. This motivated a separate question. **Does following the observed reaction pay for itself when the broader market agrees and the level has seen little recent trading?** The [exploratory protocol](m14-reaction-plan.md) fixed one specification after the main results. The same years have already influenced development, so the [continuation results](m14-reaction-results.md) need independent confirmation before any use.

## What would favor continuation?

ES may be more likely to keep moving when a reaction agrees with the developing session trend and other equity futures lead in that direction. Repeated trading near a price might instead indicate that it still attracts two-sided interest. These are hypotheses. A [three-input regression](../quant/m14_reaction.py) estimates each effect from earlier events and allows either coefficient sign.

Let r equal +1 for an upward reaction and −1 for a downward reaction. The [existing inputs](m14-features.md) are already limited to [−4, 4]. The following transformations use only observations available when the move confirms.

| Term | What it measures |
|---|---|
| `aligned_drift` | Multiply r by the ES return since 18:01 before the cash open, or by the ES return from 09:30 thereafter. One unit represents 50 basis points. At 09:30 the reference changes even if the overnight trend was strong. The cash return freezes before 16:00. |
| `aligned_breadth` | Multiply r by the 60-minute average NQ and RTY return in ES points less the ES change, scaled by 2/(A√60). A is the current typical one-minute ES range. Positive means the other futures outperformed ES in the direction of this reaction. |
| `acceptance` | Take the absolute value of the signed band occupancy input. This equals √(10q), where q is the share of available sampled prices within the frozen band over up to two uninterrupted hours strictly before the visit. |

For example, ES falls 25 basis points from the cash open and then confirms a downward move at a previous high. The aligned drift is +0.5. If it had confirmed upward instead, this term would be −0.5. If 10% of samples before the visit were in the band, acceptance is 1 in either case. This quantity cannot establish who traded at the level or how much inventory they held.

Missing drift or breadth contributes zero. There is no substitution of overnight drift for missing cash history. Of 40,618 main decisions from 2021 through December 11, 2026, 36,368 had the relevant drift and 31,329 had both drift and breadth. The study retains opportunities with missing measurements. The separate one-second feed and the half-hour training grid contribute no rows to this experiment.

## From an estimate to a decision

The [annual learner](../tools/m14_reaction.py) fits the ordinary protected gross outcome for following r divided by initial stop dollars. Training uses events since 2020 that occurred before the scoring year. Each half-hour with k known outcomes gives every one of them weight 1/(4k). Ridge regression uses the three terms and an intercept, with penalty 1,600 on each coefficient. This limits the influence of overlapping two-hour paths and shrinks estimates toward zero. Outcomes remain dependent.

Multiply predicted gross in stop units by the planned stop dollars. Require the forecast to exceed $3.72 before considering an order. A negative estimate never triggers the opposite side. At one MES with a ten-point stop, a forecast of 0.06 stop units is worth $3 gross, so the model skips that reaction. The ordinary and stressed accounts share the same decision. Neither adjusts the gate to reach a daily count.

Run `python -m unittest tests.test_m14_reaction` for the [transformation tests](../tests/test_m14_reaction.py), including the cash-open switch, reflected prices, rejection of grid inputs and independence from outcome fields. See the [study results](m14-reaction-results.md) for the full replay.
