# Follow-up to Model 6 · Joint decision at submission

This exploratory check was designed after the original study and its 2025–26 results. Keep that experiment, its selection record and its release gates unchanged. Use a single trading policy and show the costs and failure modes of the whole system. Do not select parameters, change the final trading rule or promote a policy based on this exercise.

## Decision

Use the six existing Model 6 entry triggers and exits. Observe simultaneous watches for free. Touch can submit at contact. Wait for a trigger before scoring each conditional plan. A trigger can be scored even if its later order cancels. A plan that never triggers offers no decision. The supervised target is the net result of submitting at the observed trigger including ordinary costs. Cancelled submissions earn zero. An unresolved trade has unknown payoff and cannot supply a training label. Its offer remains eligible in replay.

Combine contact features with the path through the trigger, including price, volume, level interaction and cross-market changes. Recheck projected SPY concentration using only the latest available five-minute map with at least two seconds of publication lag. No later trigger, entry, execution or maximum future excursion can enter a forecast. Stops, targets, deadlines from contact and execution delays remain fixed by plan.

Use one shared ridge regression with plan intercepts and deviations. Orient changes in outcome by the plan's direction relative to the approach. Use the same two-year half-life and prior plan means. Standardize, clip and use a fixed grid of three reaction and four context measurements, with within-plan centering. Penalize the common slopes by 12,000 and the deviations by 36,000 in the weighted sum of squared errors. Shrink predictions halfway to the corresponding prior mean. Refit each January using only earlier triggered offers, beginning with 2020 for 2021.

## One account

Apply the original session risk, fill and cooldown limits. Only an idle account can take a setup that starts at contact. When an order is submitted, discard all outstanding setups. After release and cooldown require a fresh contact. At each observed trigger time, take the highest strictly positive feasible net score. Resolve simultaneous ties by original contact time and then fixed plan order. No future trigger can take priority over a current positive decision. Once an order is submitted, wait for the resulting execution path. A cancellation, gap or unresolved position ends activity for that session.

Report a fresh USD 30,000 account for 2021–23, 2024 and 2025 through December 11, 2026. Show normal, cost, delay and joint stresses with the same predictions. Compare with a control that estimates each plan using only its trailing weighted mean at trigger. Count raw offers and actual orders separately. All figures are retrospective, including those from the latest years. No independent holdout remains.
