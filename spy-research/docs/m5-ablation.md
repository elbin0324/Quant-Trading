# Did the model benefit from remembering earlier visits?

**Small, inconsistent changes.** A model using ridge regression plus randomized trees reduced dollar forecast error by 0.176 USD² when it could see earlier probes. The 95% interval for that improvement ran from −0.240 to +0.697 USD². In 2021 earlier probes made the forecasts worse. In 2022 and 2023 they helped slightly. The full model's average error was 717.968 USD². Simply forecasting no directional advantage produced 716.116 USD².

The [plan](m5-ablation-plan.md) was recorded before this diagnostic and after the main Model 5 research. We used the same 80,422 resolved pairs across six half-years from 2021 through 2023, always fitting on earlier dates starting in 2020. Both sides of each decision were simulated at the same horizon. Each pair counted once. Many overlap. The [experiment](../tools/m5_ablation.py) reads no 2024–26 outcomes. The results have no effect on the frozen trading choices.

## What each input group contributes

Every variant sees the reaction family, direction, clock, risk and holding time. Every row is already a confirmed level test. For each group, retrain the model without those inputs and subtract the full model's mean squared error from the reduced model's error. A positive number means the group helped predict the long versus short payoff difference divided by two. Intervals below account for the 16 comparisons together using the same monthly resamples.

| Group added to the remaining inputs | Fields | Ridge change and 95% range, USD² | Ridge plus trees, USD² |
| --- | ---: | ---: | ---: |
| Earlier probes, including wicks, body, depth, activity and recovery | 25 | +0.052 [−0.604, +0.708] | +0.176 [−0.521, +0.874] |
| Current zone, competition, sweep, dwell, confirmation and approach | 39 | +0.083 [−0.998, +1.164] | +0.141 [−0.964, +1.246] |
| ES candle geometry, path and activity | 56 | −0.291 [−1.410, +0.828] | −0.193 [−1.248, +0.862] |
| Market context, options, volatility, peers and flow | 69 | −1.077 [−2.306, +0.152] | −1.015 [−2.217, +0.186] |
| All four groups together versus the 11 basic inputs | 189 | −1.387 [−4.075, +1.300] | −1.250 [−4.005, +1.504] |

Earlier tests were available on 64,061 pairs. On just those pairs, including their history improved squared error by 0.111 USD² for ridge and 0.209 USD² with trees. For the tree version, the full-sample yearly changes were −0.163 in 2021, +0.507 in 2022 and +0.079 in 2023. Earlier tests of these prices may have involved a different moving reference.

Options information was present on 29,874 of 80,422 pairs, and an active intraday VIX reading on 7,475. The external group looked harmful in isolation under either estimator, but both simultaneous intervals included zero. This grouping cannot isolate individual sources. Distance to an option wall and wall membership belong to the zone group. Selected levels still incorporate external information even when context fields are omitted.

## Does a more complex model help?

The change from adding trees to the full ridge model was +0.027 USD² [−0.169, +0.223]. Both versions were close to 50% on direction. Their mean directional contributions were about +$0.21 and +$0.20 per pair before shared exit effects or trading costs. Predictions near zero make sign accuracy sensitive to very small changes.

The [full output](../artifacts/model5/ablation.json) lists all predictors and comparisons, yearly results, risk-normalized errors and ties. Individual intervals and the simultaneous ranges are approximations based on 36 calendar months. They omit uncertainty from refitting and research on earlier versions. Correlated fields can substitute for each other. These results cannot tell us how arbitrary times away from a level would perform.
