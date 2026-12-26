# V27 · How later trades affect the current choice

At a sweep, entering now may tie up the account when a response arrives. Waiting preserves the ability to act then. The same issue arises when deciding whether to keep a runner. The [controller](../quant/m27_control.py) compares both paths on each training date using the same rule for every subsequent choice. The [model](../quant/m27_learn.py) learns the expected difference using information available at the current decision.

[Design](m27-plan.md) · [Annual fits](../artifacts/model27/fits.json) · [State builder](../quant/m27_state.py) · [Reproduction](../tools/m27_study.py)

## Comparing actions

The reference at entry is to wait until another opportunity. At an actionable +1R review, the reference is to submit an order to close every contract with the full simulated delay. A split closes one contract now and trails the remainder. Each candidate includes its own settlement, release time, interruptions and fees.

Let P be the realized session profit before entering the position, in USD. Let A and B be the position's eventual net result under the candidate and reference. B is zero when the reference is waiting. Let F and G be the net results of all later trades through the end of this session, starting from the two different settlements. Each continuation sees its own available capital and release time. Use the planned research preference

    U(P) = P − min(P, 0)² / 600.

| Training response | Total position USD |
|---|---|
| Direct | A − B |
| Local | U(P + A) − U(P + B) |
| Joint | U(P + A + F) − U(P + B + G) |

The direct response tests whether entering earns money after modeled costs. The joint response also captures displaced trades and changes to the remaining daily budget. For example, from P = 0, a USD 15 gain that prevents a later USD 20 gain has a local value of +15 and a joint value of −5 if no other entries follow. A losing entry could also block a larger loss. The entry rule requires a positive direct forecast to guard against this case. The utility penalty applies only to modeling decisions. Account cash uses actual simulated dollars.

Two effects limit the interpretation of this comparison. First, the utility function is nonlinear, so an unchanged later trade can alter the joint response even if F = G. The exported `n_suffix_changes` counts records with |joint − local| > 10⁻⁹ USD. It cannot count changed admissions on its own. Second, both training responses stop at the session boundary. The replay carries capital through subsequent dates and separately measures what would happen if each day started fresh.

## Generating the labels

1. Simulate both directions and every admissible size at every entry clock. Generate hypothetical states with P equal to 0 and −150 USD. At a first actionable +1R, evaluate static, trail and, for two or more units, split against the delayed full sale. This includes decisions the funded account never reached.
2. Use six-second execution and USD 3.72 per completed contract in training. A continuation fixes how the position will be managed after entry and how future opportunities will be traded. The 2020 seed uses the simple reference policy. Subsequent training dates use both that policy and the joint model fitted before the date's year. Both branches use the same continuation within any comparison. No step selects the best realized future action.
3. Before each year from 2021 onward, train on strictly earlier dates. The local control uses the identical sample and direct response, replacing joint utility with local utility. The current year can supply training examples only for later years. The annually updated rule approximates the value of past continuation policies. Its own future behavior can differ from those policies.

## Forecasting and sizing

A single fit per stage shares estimates across directions, sizes and actions. For entry, the state x is the 24 [market fields](../quant/m27_context.py) plus the response flag. For review, refresh the market fields and append six measurements of the open position. The archived state column `response` is named `response_flag` in the coefficients. The final six input columns `m_elapsed`, `m_fill_slip`, `m_adverse`, `m_efficiency`, `m_gain` and `m_recent` are named `log_elapsed`, `fill_slip`, `adverse`, `efficiency`, `gain` and `recent`. The state file already stores elapsed time as log₂(1 + seconds / 60), with no second transformation at prediction. The stage input has 25 fields at entry and 31 at review.

Let a be the trade side times the original outward direction. Let r be the initial stop in ticks and p the settled pre-entry session profit in cents clipped to [−15000, 0] and divided by 15000. Only the forecast input is clipped. Admission and cash calculations keep the full realized value. Let u count affected contracts. At entry and for a full static or trailing position u equals the initial quantity. For a split it equals that quantity less the contract exiting on the same terms as the reference.

* Both fits use x, a, log₂(r / 12), u, p, u × (r / 12)², p × a and a × x.
* The review fit adds a static indicator, split indicator, initial quantity and static indicator times x.
* Divide both responses by u. At entry, add USD 3.72 to both scaled responses before fitting and subtract it again when forecasting. This centers the prior on a gross change of zero with ordinary round-trip costs. At review the original fees cancel in the direct comparison.
* Give all records on a given date equal shares of one unit of weight within each stage. Center each input by its weighted training mean, divide by the larger of 0.25 and its weighted population standard deviation and clip to [−4, 4]. Fit both response columns by weighted least squares plus 200 times the sum of squared coefficients, including the two intercepts. Multiply each forecast by u to restore total dollars.

An entry requires **both** projected direct net and projected utility difference strictly above zero. Among qualifying actions choose the highest utility difference. Exact ties favor fewer contracts, then the outward direction. At review choose the highest strictly positive utility difference, with ties in the order trail, static, split. Close all if none qualify. The same fitted policy sees the stress path's own observations and feasible quantities. Its forecasts retain the ordinary cost assumption while the stressed ledger charges the full USD 6.22 per contract.

## Why so few entries passed

The [gate audit](../quant/m27_gate.py) recalculates every affordable action from the recorded state of the ordinary continuous book. Out of 6,544 opportunities, an open position blocked 120 and the risk limit blocked five. These counts leave 6,419 decisions.

| Forecasts at the same clock | Joint | Local |
|---|---:|---:|
| Neither forecast positive for any action | 5,957 | 5,997 |
| Only direct net positive | 48 | 42 |
| Only utility positive | 205 | 164 |
| Positive forecasts on different actions | 11 | 10 |
| Both positive on the same action, position entered | 198 | 203 |

Joint found a positive direct net forecast at just **257 decisions on 234 dates**. At 11 of those decisions a different action had a positive utility forecast, so combining two different sides or quantities would have overstated eligibility. Of the 198 positions entered, 194 followed the original break. Their direct net forecasts summed to +USD 328.28. The [simulated account](m27-stats.md) lost USD 2,161.40, including a gross loss of USD 785 before modeled friction. The entry forecast represents the position under historical continuation policies. The actual manager may decide differently.

**Even an optimistic count falls short of one daily entry.** Before taking the first position of a date, settled session profit is exactly zero. Evaluate each clock as a possible first entry with zero prior session profit, all sizes allowed by the USD 120 position limit and no account floor. This menu includes every action the real simulation could fund for its first entry. A first order requires both forecasts to be positive for the same action.

Only 227 such clocks existed on 191 dates. Count the first qualifying clock on each date and **every** subsequent clock, even if the position would still be open or the later score would fail. That gives at most 569 positions across 1,482 scheduled dates, or 0.384 per date. The same bound for Local is 584. These [counts](../artifacts/model27/gate.json) explain the historical cadence limit of the frozen forecasts and opportunity set. They use no future prices to generate an order and make no claim about future trading frequency.

## Checking the estimates

`Actor.entry_scores` and `Actor.review_scores` expose every feasible alternative in tie order with direct and utility forecasts in total USD. `Actor.export()` and `restore(data)` support replay from the saved states and parameters alone. The records include training dates, row counts and minimum and maximum input values before standardization. A large row count can result from pricing several actions on the same date. The rows share a market path. An input within the recorded range can still be an unfamiliar combination of features. The USD 240 size test can use risk and quantity combinations absent from training.

Run `python -m unittest tests.test_m27_learn tests.test_m27_gate` to compare the ridge fit with an independent augmented least-squares calculation and check daily weighting, the direct-profit guard, split sizing, missing evidence, replay from JSON and the upper bound on entries. The study runner checks training chronology and replays funded choices.
