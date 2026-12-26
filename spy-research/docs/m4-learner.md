# Model 4 · Estimating the net value of a confirmed reaction

The [learner](../quant/m4_learner.py) estimates **net USD per attempted trade in one simulated MES** for each available [exit plan](m4-exits.md). It starts with that plan’s historical average. A linear model and a tree ensemble estimate how the current interaction changes that average. Earlier predictions determine how much of the estimated change to retain.

Consider a plan that averaged −$4.50 and whose uncalibrated forecast is +$7.50. The estimated improvement is $12. If earlier forecasts support a multiplier of 0.25, the calibrated estimate is −$4.50 + $3 = **−$1.50**. These numbers are illustrative. The [account rules](m4-plan.md) specify how the study compares forecasts and decides whether to enter.

## Which outcomes enter the model?

The first fit uses January through June 2020. Forecast the next six months with parameters fixed, then refit each January and July on all earlier session dates. July through December 2020 provide the first out-of-sample calibration observations. Portfolio comparisons start in January 2021.

* Learn from the full net dollar result of every resolved action, including actions that would have been blocked by an open position. Each entry already includes the modeled round trip once. A canceled order contributes zero. Keep the full size of gap losses and large gains.
* An unresolved action can receive a forecast. It contributes no payoff to training or calibration.
* Use one event per decision second, with the same market predictors for each of its exit choices. For training, let K count the resolved plans at that instant, H the distinct decision times in that half-hour and D those in the session, counting times with a resolved action. Each action gets weight 1 / (K √(H D)). This limits the influence of many nearby decisions describing the same path. The counts are computed only for completed historical sessions.

Forecasting reads the supplied `x_*` fields and the proposed plan, signal mark, stop, target and time limit. The full feature set includes the level interaction, earlier visits and [market context](m4-context.md). Execution prices, realized duration, excursions and other outcome fields are unavailable to the scorer.

## Why use a scale when the answer is in dollars?

A one-point surprise matters more for a tight scalp than for a two-hour trade. Use the following quantities to scale training errors. Let R and T be the absolute distances from the signal mark to the initial stop and target, each at $5 per point. Let A be the trailing one-minute range estimate in points and M the **nominal** time limit in minutes.

```text
V = 5 × A × √(π M / 8)
T = max(2R, V) for a plan without a target
S = max(5, min(V, √(R T)))
```

V approximates the standard deviation of a driftless price move using the expected high-low range of Brownian motion. The square root of R × T gives the terminal standard deviation for a driftless continuous path stopped at either of two fixed boundaries without a time limit. The smaller proxy, floored at $5, is a scaling convention. Neither expression models stop latency, gaps, trailing exits or early session cutoffs. The proxy target never creates an order.

The linear inputs append six action fields to the market predictors. They are R, R divided by 5A, the actual target-to-stop ratio or zero if absent, the nominal horizon in seconds, V/R and S. A forecast returns to dollars before calibration or comparison with another plan. The plan’s historical dollar average stays fixed if calibration finds no incremental skill.

## How the plans share information

For each plan, compute the weighted mean net dollars B. Standardize each input using its plan’s weighted mean and population standard deviation. Replace a deviation below 10⁻⁹ with one, clip the standardized inputs at ±4, then subtract their weighted mean again. Call the resulting vector z.

The linear fit predicts two responses. With N denoting the realized net dollars, the first is (N − B)/S. The second is the square of min(N, 0)/S, centered on its weighted plan average L. For each response, predict with z times a shared coefficient vector plus a plan-specific deviation. Minimize the weighted mean squared error across all plans plus 0.75 times the squared norm of the shared vector and the sum of squared norms of the deviations. This lets a signal carry across plans while allowing a different effect on a scalp and a longer hold.

Average the first response’s remaining errors across plans at each decision time. Use a single histogram gradient boosting regressor on these event averages with only the shared market inputs. Sum the action weights within each event and rescale the event weights to mean one.

| Setting | Fixed value |
| --- | --- |
| Loss, iterations, learning rate | Squared error, 40, 0.05 |
| Depth, leaves, bins | 3, 6, 32 |
| Feature fraction per split | 0.7 |
| Minimum observations per leaf | Larger of 80 and the event count divided by 80, rounded down |
| L2 regularization, seed, early stopping | 128, 4102, off |

Multiply the sum of the first linear prediction and tree correction by S. Subtract this dollar change’s weighted in-sample mean for that plan, then add B. The result is `raw`. The centering preserves each plan’s average forecast in training.

The second linear prediction plus L estimates the scaled downside moment. Floor that estimate at zero, take its square root and multiply by S to obtain `uncertainty`. This estimates the root mean square of losses, counting a profitable event as zero. It can reach zero when the linear fit extrapolates. It provides neither a bound on the loss nor a confidence interval for the forecast. It does not enter the entry rule.

## How calibration handles overlapping outcomes

Keep every earlier out-of-sample raw forecast with a resolved payoff. Recompute weights on those completed half-years. Within each plan and half-year, subtract weighted means from the dollar forecasts and realized net dollars to obtain u and v. This removes differences in average forecasts across refits.

For one plan, sum the weighted products u × v and u² within each session d to obtain C_d and V_d. Pool all earlier sessions with that plan. With n sessions, use

```text
b = Σ C_d / Σ V_d
se = √(n / (n − 1) × Σ (C_d − b V_d)²) / Σ V_d
multiplier = clip(b / (1 + (se / 0.5)²), 0, 1)
score = B + multiplier × (raw − B)
```

The multiplier becomes zero with fewer than two sessions, total V below 10⁻¹² or a nonpositive slope. A session-clustered standard error of 0.5 halves a positive slope before clipping. This regularization is fixed in advance. The adjustment permits dependence within a session. It cannot account for persistent dependence across dates, regime changes or selection among competing rules. A single slope for each plan can also miss a useful signal confined to one time of day.

## Replay and verify

With the research dependencies installed, supply the sorted action panel from [the replay](../quant/m4_replay.py). The returned table preserves the input index and leaves periods outside the requested half-years blank. Save and reload the fitted parameters as ordinary JSON.

```python
import json
from quant import m4_learner

models = {}
q = "2021-01-01"
walk = m4_learner.predict(panel, [q], models=models)
model = json.loads(json.dumps(models[q], allow_nan=False))
rows = panel.loc[(panel.date >= q) & (panel.date < "2021-07-01")]
inputs = ["plan", "mark", "stop", "target", "horizon", *model["features"]]
replayed = m4_learner.score_many(model, rows[inputs])
```

Run `python -m unittest tests.test_m4_learner` for [synthetic checks](../tests/test_m4_learner.py) of chronological isolation, action weighting, payoff scaling, calibration, joint regression and numerical parity with scikit-learn and the saved forecasts.
