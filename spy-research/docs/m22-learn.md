# V22 entry value in dollars

The [plan](m22-plan.md) fixes one trailing rule. At each visit the [learner](../quant/m22_learn.py) asks which side of that policy can pay an ordinary $3.72 round trip. The 10-minute and 30-minute experiments run the same code with distinct outcome tables. Both retain the V21 visit IDs and planned stops.

## Training

Let `L` and `S` be long and short gross dollars from a single MES equivalent using the ordinary six-second delayed trailing policy. Only complete pairs enter the historical fit. Interruption recoveries with observed marks count as priced under the study's convention. Unpriced pairs are omitted from training and retained on the evaluation clock. Identical training IDs feed both specifications. An event in a given year can first contribute to the following January's fit.

* Core uses the original V21 FULL chart and prior-visit fields. When the approach `d` is positive, its two targets are `L,S`. When negative they are `S,L`. This pools upward and downward approaches for following and fading.
* Market adds the [signed market context](../quant/m22_context.py) and directly predicts `L,S`. It can represent long and short asymmetry. It must also learn how to translate an approach-relative predictor into a market-side recommendation.

Each target has its own squared-error regression using the V21 boosting settings. All four regressions use gross cents divided by 100, without stop normalization. This gives large moves more influence on fitting than in V21. Core and Market also differ in feature sets and response coordinates. The comparison cannot identify the independent value of the extra inputs.

## Decision and replay

For Core, report half the sum of the two forecasts as common and half their difference as directional. For Market, multiply the half-difference by `d` to recover the same approach-relative reporting convention. A positive directional forecast favors following. Take market side `d × sign(direction)` only when the larger forecast exceeds $3.72 plus the 1e−12 numerical tolerance and the forecasts differ. Apply the same entry instruction at both execution delays.

Each management flag is one at decision time. This is an instruction to trail if the leg reaches an actionable +R. A position stopped earlier never activates the rule. The flags carry no information about subsequent price paths.

`fit(events, paths)` exports annual scores and JSON-compatible models. `predict(events, fits)` reconstructs scores from the features alone. Models are indexed by year, then `base` or `full`, then `follow` and `fade` or `long` and `short`. Support counts, omitted counts, training dates, ordered fields, intercepts and all tree nodes are retained. The software verifies exported predictions against the fitted estimator. The two horizons use separate model files.

`python -m unittest tests.test_m22_learn` checks both coordinate conventions, the dollar scale, chronology, unpriced pairs, data alignment and independence from stress labels on synthetic inputs.

## What the saved trees show

The 30-minute Market forecast peaked at $3.5904 gross and the 10-minute version at $3.5204. Neither reached the frozen cost threshold. Core approved 619 and 778 visits respectively. This difference warrants checking the learner's representation as well as the data.

Each Market horizon contains 384 trees across six evaluation years, two targets and 32 rounds. In the 30-minute version, six trees used the signed approach `a_d`, all in the 2022 fit. None selected it as the first split. The 10-minute version never selected that feature. Neither horizon selected the original level sign `a_level_d`. Other predictors can carry indirect information about direction. Split counts alone do not measure a variable's value.

A synthetic test in [the suite](../tests/test_m22_learn.py) gives equal weight to four combinations of rising or falling approaches and first or repeat visits, with 360 observations per combination. Following earns $12.50 on a repeat, fading earns $12.50 on a first visit, and the opposite action loses the same amount. For a raw market side, knowing either input alone leaves its expected payoff at zero. A depth-two tree could represent the full rule, but the greedy fit finds no useful first split. Market abstains in all four cases. Core chooses all four sides correctly because the response is already expressed relative to the approach. This example demonstrates a limitation of the representation. It supplies no evidence that the same payoff rule exists in ES prices.
