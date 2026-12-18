# Model 9 · When should a trader change direction or take profit?

**A change of direction needs fresh evidence at the level. A change of exit needs evidence that the payoff improves after costs.** The [study plan](m9-plan.md) separates these decisions because a model can get the direction right and still give back a gain, pay too much for a small move or tie up the account during a better opportunity.

## Can the model buy a rejection at resistance?

In [Model 8](m8-direction.md), the forecast overrode 217 of 238 recent rejections. Taking the conventional side on those same fills would have added $3,040. The comparison went the other way in development, when overriding the rejection added $1,715. Reversing every disputed trade after inspecting those dates would build the answer into the rule.

The detector reviewer proposed keeping a fast sweep and a later sustained rejection as separate observations within one family. The risk concern was double counting. A second move through the band could otherwise count as both a new break and a failed rejection. We agreed to use the original band, keep the earlier signal intact and give a later failure one identity. The model can pass on an opportunity. Its estimate cannot reverse that opportunity's side.

Consider the first development example of an approach from below followed by a sweep, sustained rejection and failed rejection. On January 4, 2021, ES entered the 3,748.50–3,749.00 band around the prior close at 00:55:26 Eastern. It reached 3,749.25 and came back. The [three decisions](../artifacts/model9/offers.csv.gz) shared the contact at session second 24,926.

| Eastern time | ES mark | New evidence | Permitted side | Forecast net after $3.72 |
| --- | ---: | --- | --- | ---: |
| 00:56:32 | 3,748.25 | Sweep returned below the band | Short | −$4.28 |
| 00:56:56 | 3,747.75 | Rejection held below the band | Short | −$4.63 |
| 00:59:06 | 3,749.50 | Sustained acceptance above the band confirmed failure | Long | −$4.13 |

The model passed on all three. This sequence was selected for the pattern alone. Under the [five setup rules](m9-events.md), a fast sweep alone can precede a break. Only a sustained rejection starts the 12-minute watch for failure. A successful retest ends the corresponding watch after a break. If the account took the earlier trade, the fresh-contact rule prevents a second entry from the same contact. Waiting for a failure also means missing trades on which the first move held.

## How often did a second signal appear?

The [Model 8 panel](m8-panel.md) had 45,539 signals from 32,586 contacts in 2021–23. The [new detector](../quant/m9_events.py) produced **55,206 signals on the same contacts**. The number of contacts with multiple signals rose from 12,331 to 19,247, or 59% of contacts.

| Observed in development | Decisions | Later qualifying event on that contact |
| --- | ---: | --- |
| Sweep | 9,071 | 5,207 sustained rejections, 1,699 breaks |
| Sustained rejection | 15,581 | 6,274 failed rejections (40.3%) |
| Accepted break | 14,840 | 5,040 failed breakouts (34.0%) and 4,400 retests (29.6%) |

These are frequencies of observed sequences. The original trade might already have taken profit, stopped or never entered. An interruption, a time limit or a move that failed to qualify could all end a sequence. To reproduce, group the 2021–23 [decision records](../tools/m9_events.py) by session date and contact second, then order by trigger time. Separate sweeps from sustained rejections and use the new family for failed breakouts. One sequence can contribute to two rows.

## Why model the payoff for each exit?

The exit reviewer proposed [varying the stop and the profit target separately](m9-exits.md). [Model 8's target replay](m8-targets.md) shows why. Removing the target added $2,896.25 on the original recent entries, but 47 of the original target winners became losses. After accounting for trades displaced or added, the improvement fell by $776.46. That account still lost $1,253.84.

Consider one simulated MES at $5 a point, a ten-point stop and $3.72 in round-trip costs. If every trade filled exactly at one of its two barriers, a ten-point target would need a **53.72%** win rate to break even. A five-point target with the same stop would need **71.63%**. A higher hit rate can hide a worse dollar result. Actual fills can overshoot, hit the time limit or arrive after an interruption.

The [payoff model](m9-learning.md) estimates the chance of positive gross profit under each exit rule. It also estimates the mean gain on positive outcomes and the mean loss on all other outcomes, including flat trades. It combines those estimates and subtracts costs. One contract must exit in full. The stop distance is set from observations available at the signal and applied to the delayed fill. That can move the stop relative to the original level. A delay or jump can make the loss exceed the budget.

## How much evidence justifies changing exits?

Selecting the largest of eight estimated payoffs favors noisy estimates. Labeling each signal with its most profitable exit in hindsight would reward the occasional lucky path. The team agreed on two checks. First compare each alternative with the symmetric exit on the same earlier signals within each setup. Then require the conditional forecast to favor that change on the current signal. Credit the smaller of the two estimated advantages. If the evidence is weak, keep the symmetric exit. That conservative score can differ from the raw payoff forecast.

Signals from different contacts can also share much of the next 90 minutes. In development, 53,328 of the 55,206 decisions came less than 90 minutes after another signal that session. The first check groups observations by date for uncertainty and uses a one-sided Bonferroni adjustment for **35 comparisons per fit** across five setups and seven alternatives. It shrinks the estimated advantage toward zero. This is an approximate guard against searching the menu. Dependence across days, repeated annual fits and earlier experiments on the same history still matter.

## Which comparisons answer the question?

* **Learned entry.** Compare the richer forecast with a simple model using the same exit and matched observations. Score the forecasts on all comparable opportunities. Separately compare each chronological account with a rule that takes the first eligible setup.
* **Exit management.** Hold entries fixed to measure the direct effect of changing the stop, target or deadline. Replay each account independently to include changes in later eligibility, realized risk and cooldown. The fixed-entry total can include overlapping trades that one account could never take. A [separate replay](m9-bridge.md) asks the same question on Model 8's original sides and scores.
* **Exit selection.** Compare `switch` with `base` to change only the exit choice while keeping the original entry scores. Compare `joint` with `switch` to see what changing those scores and thresholds adds. The `rule` account tests a different hypothesis. It aims for a smaller, quicker profit on rejections and failed breakouts, and lets gains run on the three continuation setups. It uses its own forecasts, so its comparison combines entry and exit effects.
* **The whole strategy.** Compare net dollars on the same scheduled dates, including idle dates, and repeat with slower fills and higher costs. Resampling whole months together preserves the pairing. It cannot create new market regimes, reproduce live fills or erase earlier studies' use of these dates.

## Could a looser entry threshold deliver one to three trades a day?

The development results raised a further question. The primary account completed 306 trades in 749 scheduled sessions. **Even before account limits, only 308 windows cleared the cost hurdle.** The review extended that count to the later periods. For each date and window, take the highest gross score in the [offers](../artifacts/model9/offers.csv.gz). The last two columns count windows with a peak above $3.72 and the number of distinct dates represented.

| Period | Signals | Windows with signals | Dates with signals | Joint above cost, windows / dates | Rule above cost, windows / dates |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 55,206 | 2,015 | 673 | 308 / 210 | 51 / 45 |
| 2024 | 17,141 | 688 | 230 | 6 / 6 | 8 / 8 |
| 2025–26 through Dec 11 | 43,282 | 1,290 | 432 | 1 / 1 | 33 / 31 |

The rolling threshold removed no additional windows under either forecast in any period. Removing that threshold alone could never have brought these accounts to one trade per scheduled date.

We debated whether to try another learned exit comparison to increase activity. Shrinking the estimated difference between two exits by a fixed positive fraction would leave their ranking unchanged. Adding a different rule after seeing the shortfall would also introduce another selection decision. Instead the [participation diagnostic](m9-participation.md) keeps the forecasts fixed and allows the threshold to fall below zero. That measures what happens when the model accepts trades it expects to lose money on after costs. It also tests the existing setup-specific exits on the same entries.

## What does one recent trade tell us?

From January 2025 through December 11, 2026, the selector retained the symmetric exit on all 43,282 signals. The account earned $85.03 on one trade in 484 scheduled sessions. Even cash beat the first-eligible rule, which lost $6,364.10. One trade tells us little about future drawdown, and identical exits provide no evidence of an improvement from switching.

This prompted [Model 9B](m9-direct.md). The model and risk reviewers proposed forecasting the dollar outcome of the fixed setup-specific exits directly, using a tree ensemble and a linear comparison. Keeping the same side, exit, predictors and cost hurdle makes prediction errors comparable. The tree ensemble reduced recent mean squared dollar error by about 0.05% against the three-part rule. Its highest gross forecast across all periods was $2.74. It never entered. The direct linear model traded 21 times in the recent period and lost $81.87.

## Independent review

The risk reviewer ran separate calculations on the local research files. These were one-time checks alongside the [packaged verifier](../quant/m9_verify.py).

* A second replay processed 800 synthetic tapes one observation at a time. Both sides, both delays and eight exits gave 25,600 cases. The order clocks, exit reasons, initial stops and targets, gross results and sampled drawdowns matched.
* SQL reconstructed the rolling signal counts, weights and date-level uncertainty for 210 paired estimates across six annual fits. The weighted means, standard errors and adjusted advantages agreed within 10⁻¹⁵ in units of baseline risk.
* For Model 9B, the review checked the ridge equations and recomputed the leaf values of all 576 trees from months excluded from each tree's split search. Both sets of forecasts agreed within $0.00000001 across 115,629 evaluation and 28,036 calibration rows.
* A separate account calculation reproduced counts, completed net and unresolved orders in 84 participation comparisons and 12 direct-model comparisons under ordinary and combined stress. The relaxed joint screen left two positions unresolved in the recent period, on April 27 and November 11, 2026. Its completed trades cannot establish a full account result.

These checks share the market archive and some intermediate records. They cannot authenticate quotes, recover missed price moves or establish executable MES fills. Model 9B reuses periods whose results prompted its design. A fresh forward sample would be needed to test whether any advantage persists.
