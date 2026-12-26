# Model 8 · What should we borrow from the X posts?

**Test whether the observed reaction changes the odds of a trade working. Keep the options evidence optional.** The team agreed on that much. We disagreed over which opportunities to test, how to let a winning trade run and what would justify risking more. The [protocol](m8-plan.md) records the decisions before the account results.

## Which claim could fail a fair test?

The [December cases](m7-call-check.md) suggest three separate decisions. Mark a location, wait for price to respond, then decide whether the move has enough support to continue. On December 16 the first SPY rejection failed. A revision at 10:36 could only produce a new signal. On December 15 ES reached 6,967 after 139 minutes and a 27.50-point adverse move from the first complete minute's open. An immediate short under the existing risk limits could not have held through that path.

* **Opportunity selection.** The modeling reviewer initially proposed keeping every Model 7 reaction fixed and removing the option predictors. The options reviewer objected that a put or call peak could create a level, strengthen a nearby zone or suppress the next contact. The detector reviewer [rebuilt the map](m8-panel.md) without either peak. This removed 3,282 old signals and introduced 1,788 others across the main archive. All Model 8 forecast comparisons start with the same ES opportunities. This answers whether option context helps at an independently identified level. It leaves open whether an option level alone can create a useful new trade.
* **Exposure.** The data reviewer pointed out that [Quant Data describes its ES conversion](https://help.quantdata.us/en/articles/17701536-gex-levels-for-es-and-nq-futures-spx-and-ndx-gamma-exposure) using SPX options. Our long SPY history reprices old books. Its five-minute changes can arise from price and time alone. The team retained three separate tests for concentration by expiry, a call-minus-put convention and changes. Each addition must improve on its parent on matched observations. A [separate snapshot study](m8-snapshots.md) addresses what actually changed in a short intraday archive. Neither source identifies dealer inventory.
* **Direction and exits.** The [loss reviewer](m8-losses.md) proposed testing continuation after acceptance with cross-market confirmation, room to the next level and an uncapped winner. The modeling reviewer favored equal barriers on both sides to isolate direction. With symmetric exits, opposite positions on a shared fill have equal and opposite gross dollars. The team kept that test primary. The [adaptive exits](m7-results.md#why-the-exits-matter) remain a possibility for future research. Removing the best two recent days erased the profit.
* **Risk.** The risk reviewer separated increasing contracts from moving the stop. More contracts multiply both the payoff and the fee on an unchanged trade. A wider stop also changes the exit and which later signals can fit. The [risk study](m8-risk.md) compares both changes on the original entries and in accounts that can skip a trade or take a different one. The primary study stays at one simulated MES on USD 30,000.

## Why a confirmed move still needs a forecast

On the **Model 7 development** sample, use the conventional side for every resolved trigger. Continue in the approach direction on a break or retest and reverse on a rejection or sweep. Measure how much of the available dollar movement went the right way, weighting larger moves more heavily.

| Reaction | Resolved triggers | Mean absolute move | Favorable share | Share needed for $3.72 costs |
| --- | ---: | ---: | ---: | ---: |
| Break | 15,075 | $40.39 | 50.4% | 54.6% |
| Retest | 4,461 | $38.01 | 51.2% | 54.9% |
| Rejection | 17,491 | $37.69 | 49.6% | 54.9% |
| Sweep | 9,228 | $42.15 | 49.2% | 54.4% |

The required edge depends on the clock and barrier. Before 09:30 Eastern, the 22,607 triggers with barriers of at most ten points needed 57.0% favorable movement. Between 09:30 and 12:30, the 4,322 triggers above 15 points needed 52.5%. A forecast in dollars can rise just because more movement is available. That motivated a common movement estimate, a separate model for direction, and comparisons against clock and risk alone.

**A remaining concern.** The risk reviewer argued that an estimate barely above cost can come from noisy forecasts. The team kept that threshold for entering the simulation and required separate evidence for trusting the result. The predicted share must be checked against actual movement, and net improvement over simpler decisions must survive resampling. A weak score can leave the account idle and fail the participation goal.

The [reaction model](../quant/m8_learn.py) adds both the observed level response and volatility context, including interactions with lagged Cboe indexes. Its comparison with trend measures those inputs together. The next three comparisons isolate the incremental SPY chain inputs on the dates where they are available.

The loss reviewer's room filter raised another timing problem. Of the breaks, 96.3% had a qualifying rival ahead at contact. Only 69.3% still had positive distance to that frozen edge at the trigger, and 24.6% had more than one planned barrier left. The contact field only looks along the approach. A separate next-level strategy would need a target in the chosen direction and a test of which price arrived first.

## Audit the figures

Use [the Model 7 loader](../tools/m7_panel.py) with 2021–23. The 46,261 offers came from 33,077 unique date and contact-time pairs. Omit six unresolved outcomes. There were no cancellations. For each group take the mean absolute ordinary long `gross` as M. Sum positive parts of conventional side times `gross` and divide by the sum of absolute `gross`. Break-even is ½ + 3.72 / (2M). Use `trigger` for the clock and `z_pts` for width. On breaks with `x_has_room`, subtract `d × (trigger_mark − mark)` from `x_room` and compare with zero and `z_pts`, counting all resolved breaks in each denominator.

Several reactions can share one future path. None of these counts or averages gives an account profit. The [annual comparison](m8-plan.md) uses chronological fills, all scheduled dates and whole-month resampling. Earlier projects already examined the archive. Even a favorable comparison here would need confirmation on new dates.
