# V17 · Can a price level predict the next half hour on a fixed clock?

The six-member system review and project lead changed the research question after the first V16 results. This protocol precedes V17 model scoring. The years are familiar. No trade count, gate or model will be tuned to the results.

## Why change the unit of observation?

V16 approved very few entries, and every approval followed the incoming move. Learning a more flexible position inside the same first-contact sample may mostly select volatile paths. A proposal to require a breakout and a confirmed pullback before entry would further restrict the sample. We will instead observe all eligible half-hour clocks, including those without any break, and encode the preceding reaction. The main comparison isolates the incremental information of ETF breadth. Differences against V16 also change clocks, inputs, model and exits, so those differences cannot isolate a single causal improvement.

## Observation and execution

Use the V15 scheduled calendar, ES archive and exclusions. Seed in 2020. Evaluate January 2021 through December 11, 2026. Evaluate each eligible half hour from 19:00 Eastern on the previous day through 16:00, requiring a current observed ES price no older than six seconds, the established quality test and 45 minutes of continuous history including the warmup. Drop the pre-June 28, 2021 16:00 slot because of the former futures pause. The matched ETF comparison is 10:30 through 15:30, eleven cash clocks, ensuring all 45 minutes are in cash hours. The other clocks remain in the futures experiment.

At each decision, price an order on either side. Enter after six seconds, protect at the preceding 15-minute ES range clipped to 4–20 points from the fill, pay a further six seconds after a sampled stop trigger. Exit at the first observation at or after 1,790 seconds from the decision if earlier, leaving a ten-second buffer before the next clock. Stress uses 12 seconds each way and $6.22 instead of $3.72 round trip. Preserve V15 gap, commitment, occupancy and financial rules. These use sampled marks. Protective stops are monitored between decisions. No take-profit barrier. No per-day transaction minimum or maximum.

## Design contrasts

Use a low-capacity mirrored model to avoid learning an unconditional long bias as a directional signal. Scale both side-specific ordinary gross labels by $5 times stop distance. Fit C to their half sum using an intercept and the absolute values of predictors centered by earlier training means. Fit D to their half difference using only signed predictors and no intercept. Both use ridge penalty 1,600 on every coefficient including the common intercept. Train each January on earlier years only, omitting missing and canceled responses. Multiply scores back into dollars. Approve the sign of D if D is nonzero and C + |D| exceeds $3.72 by more than 1e−12. Stress retains the same predictions and gates.

* **Momentum.** Last 15-minute net ES change divided by stop distance, cash clocks only.
* **ES.** Add signed impulse for the first ten of those 15 minutes, 15-minute close location, change pressure in the last five minutes, lagged ES return in points from minute −16 through −1 divided by stop distance, and signed distance outside the preceding frozen 30-minute range at minute −5. Include separate hold, retest and failure indicators for how that excursion resolved over the last five minutes. Preserve clocks with no excursion.
* **Breadth.** Add four fixed inputs over the lagged 15 minutes ending one minute before the decision. Use mean fractional returns of XLK, XLF, XLP and XLY relative to SPY, mean sign of those four returns, XLY minus XLP, and HYG minus TLT. Multiply fractional spreads by 500. Clip all directional inputs to ±4. Unavailable ETF context enters training as neutral. At scoring use the exact ES-only forecast if coverage fails. Avoid choosing individual companies on historical performance.
* **All hours.** Fit the ES terms on all eligible clocks. The combined account uses the breadth model during the eleven cash clocks and the all-hours forecast otherwise, including the ES fallback rule. No additional fitted model.

Report ordinary paired gross dollar squared-error differences (both sides averaged) on cash clocks, breadth minus ES, plus directional/common components, comparison with zero, funded daily net and how much cash came from changed decisions. Compare the combined account against all-hours ES independently. Also report unconditional long and prior momentum diagnostics. Disclose predicted versus realized net conditional on approval, sensitivity to stop width and concentration. Use paired 5,000 whole calendar month draws seeded 4017. Keep V15 financial and participation criteria on both the whole sample and recent attendance. Score every candidate and retain idle dates.

## Separate later-week check for V16 and V17

We located the [Kaggle archive](https://www.kaggle.com/datasets/brtnsmth/intraday-market-data/versions/373) week ending December 18 after freezing V16. Keep it out of all training and model choices. Run the unchanged 2026 fits on eligible dates only. December 14–16 fall inside the established quarterly roll exclusion. December 17–18 appeared in the SPY public-post review. This is a data and implementation check with two dates, not an independent profitability test. Use separate $30,000 simulations. No prospective or live claims.
