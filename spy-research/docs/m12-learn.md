# Models 11 and 12 · How much is a second look worth?

**Only one historical recheck contributed a nonzero payoff to the original wait model.** The [seed audit](../artifacts/model12/seed.json) found 18,051 returns with 17,881 rechecks in the second half of 2020. One short on September 3 qualified with an estimated gain of $0.38. It lost $43.72. No recheck in 2021–26 cleared costs. The trees could only estimate zero or a loss from this history. Linear regression can extrapolate above zero even from a single loss. It produced 71,986 decisions to wait, with a maximum estimated gain below one third of a cent. None led to a trade. This sample provides no evidence that waiting improves performance.

At a swing return, [Model 11](m12-plan.md) can buy, sell or pass. Model 12 can also wait for one recheck. The [learner](../quant/m12_learn.py) forecasts **ordinary net dollars per MES**. For example, if entering now were worth $0.30 and waiting were worth $0.50, Model 12 would wait. A later timeout may still produce a trade or a pass. Both entries share the original ten-minute deadline.

## Estimating the two sides

Fit separate models at first contact and at recheck. Each uses every historical opportunity at that stage with both ordinary protected outcomes known, including cancellations. Even an opportunity the account could never have taken supplies evidence. Neither the presence of a recheck nor its outcome determines eligibility at first contact. Predict every test observation, including any that will fail to fill or resolve.

* Use the frozen stop in dollars, R = 5 × distance in points. For each side, take its ordinary net plus $3.72, divide by R and cap the result at ±4 for training. On filled trades this is capped gross in risk units. A cancellation earns zero net, giving a training response of $3.72/R. At prediction time multiply by R and subtract $3.72. The prior for an entry is a loss of one round trip.
* Fit both responses jointly, ordered as following and fading the approach. At a prior high, following means buying. At a low, it means selling. Return both estimates in actual long and short coordinates. Choose the higher one, following on an exact tie. Enter only for **strictly positive** predicted net. Keep the unscreened side for the direction control.
* Both models see the approach sign, frozen volatility, swing geometry, clock and [market context](m12-context.md) observed by their decision time. The immediate geometry control omits context except for the clock. The shifted reference map, executions, stress data and future states are excluded from predictors.

## Learning to wait

The first six months of 2020 train the recheck policy for the second half. From 2021 onward all fits use complete prior calendar years, expanding from 2020. Keep each historical recheck choice frozen. For example, if the older fit chose a long and the short later won, use the long's result even if the latest fit would choose the short.

For each first contact from July 2020 onward, assign zero to a missing recheck, pass or cancellation. For a chosen fill, cap its training gross at ±4R as above, subtract $3.72 and divide by R. Exclude a chosen unresolved outcome. Fit this response at the **first-contact** state, multiply the prediction by R, and compare it with both immediate net values and zero. The prior for waiting is zero. A tie at zero passes. A positive tie between waiting and entering favors entering. If waiting wins, only the selected recheck can place an order for this contact. Other contacts remain eligible in the meantime.

**All realized results retain their full size.** The four-risk-unit limit bounds training influence and can change the forecast when tail outcomes matter. The recheck model can change across years, so older realized choices estimate the value of following a sequence of earlier policies. Account availability and the opportunity cost of an occupied position enter the chronological replay separately.

## Estimation and verification

Each complete pair or wait response has equal weight. Rescale all weights by one common factor so they sum to the number of represented dates. This expresses shrinkage in session units and avoids using [later event counts](m5-revision.md) to change a specific signal's influence. Skip a fit with fewer than six represented months.

Average two estimates equally, reusing the [Model 9 estimators](m9-adapt.md). Ridge standardizes predictors using training observations, clips at four standard deviations and centers again. Its slope penalty is half the training weight, with 30 session units at zero for the intercept. For each of 48 depth-three trees, randomly select half the earlier calendar months, rounded down, to find splits. The remaining months supply leaf means with ten session units at zero. Each leaf requires at least 20 discovery observations and 5% of discovery weight. Consider up to eight randomly selected predictors per split. Reset the seed to 12026 at each fit and average trees in a fixed order.

The [fit driver](../tools/m12_fit.py) scores the separate one-second sample with the same annual fits. Its rows never enter training. [Fit records](../artifacts/model12/fits.json) list features and training windows. The field `scored` includes both tapes and `extra_scored` counts the secondary tape. Run `python -m tools.m12_wait_audit` with the private panels to reproduce the initial selection and count the nonzero historical labels for each annual wait model.

## Exploratory follow-up after the original screen stayed flat

The [boosted model](../quant/m12_boost.py) keeps the contacts, features, forecast dates, ten-minute deadline, costs and positive entry requirement. It uses uncapped outcomes and estimates two quantities separately. Let L and S be ordinary protected net dollars on the long and short. Let d equal +1 at a prior high and −1 at a low.

| Regression target | Formula | Interpretation |
| --- | --- | --- |
| Common | ((L + S) / 2 + $3.72) / R | The component shared across directions, including the effect of their different stop times |
| Direction | d × (L − S) / (2R) | Half the difference between following and fading, in risk units |

Multiply the common forecast by R and subtract $3.72. Add the direction forecast times d × R for the long and subtract it for the short. Cancellations still pay zero net. Train a third regression at first contact on the **uncapped** net in risk units of the historical boosted recheck choice, retaining passes, failed watches and cancellations as zeros. The [exploratory fit records](../artifacts/model12/boost-fits.json) contain a separate `seed_record` for the first six months of recheck forecasts.

The boosted recheck policy selected 54 of 17,881 checks on 19 dates in the second half of 2020. Their combined hypothetical net was −$620.88 before enforcing account availability. These were the only nonzero responses for the 2021 wait model. By 2026 the wait model had 204,720 historical examples but just **150 nonzero responses on 85 dates**. Of the [93,422 waits](../artifacts/model12/boost.json) chosen in 2021–26, 40 led to an order proposal. The remaining waits earned zero. A positive wait estimate usually corresponded to no position.

For each target use histogram gradient boosting with squared error, 64 iterations, learning rate 0.06, at most seven leaves per tree, at least 200 examples per leaf, 63 bins, L2 regularization of 100 and seed 12026. Use equal observation weights and disable early stopping. Because both the estimator and treatment of extreme payoffs changed, a result difference cannot isolate the contribution of either. The same periods informed this follow-up. Keep it separate from the original test.

Run `python -m unittest tests.test_m12_learn tests.test_m12_boost tests.test_m9_adapt` with the research dependencies to check chronology, frozen choices, missing outcomes, cost thresholds, month separation and deterministic replay.
