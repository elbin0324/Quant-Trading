# Model 6 · What is each plan worth at first contact?

At the first qualifying ES touch, the [learner](../quant/m6_learn.py) estimates net dollars on one simulated MES for every [entry and exit plan](m6-plan.md). A plan includes its trigger, execution delays, stop, any target and deadline. The forecast covers the full decision to wait, including the possibility that no order fills.

For example, suppose five equally weighted contacts lead to three expired watches, one $20 gross winner and one $10 gross loser. After two $3.72 round trips, the plan earns $2.56 across the five contacts. At first touch its average value is **$0.512 per contact**. The $1.28 average per fill answers a different question because the trigger is still unknown.

## What the models learn

Each row is one contact with six mutually exclusive alternatives. Completed fills contribute actual simulated gross less the ordinary round trip. A cancellation before entry or expired watch contributes zero. An unresolved position has no known payoff and drops out only for that plan. Keep the full size of losses, including gap exits. Account limits and decisions to abstain never select the training rows.

The inputs are finite `x_` measurements frozen at contact. The approach sets the orientation. Neither subsequent confirmation nor execution fields enter the features. Every stage assigns a contact from d calendar days before the refit weight 2^(−d/730). [Model 5’s weighting review](m5-revision.md) showed why later contacts in a session must have no effect on this weight.

For each plan, compute the weighted prior net mean M. Center predictors on weighted training means, divide by weighted standard deviations floored at 10⁻⁸, clip to ±4 and center again. Reuse the same transformations for later forecasts.

* **Ridge** estimates a separate linear adjustment to M for each plan. Minimize weighted squared error plus 1,000 times the sum of squared coefficients. M stays unpenalized.
* **Extremely randomized trees** estimate net dollars directly. Plans with the same resolved rows share splits and have distinct leaf values. Use 48 trees with depth at most five, a 10% feature fraction, at least the larger of 80 and floor(training rows / 200) observations per leaf, no bootstrap and seed 606.

## How calibration and selection work

Fit each January and July using earlier sessions only. The initial fit on the first half of 2020 forecasts the second half. Starting in January 2021, calibrate each plan on the accumulated forecasts made for earlier held-out half-years. Each earlier forecast retains its own historical mean M. The calibration never recomputes that mean with later data.

For earlier ridge and tree forecasts R and T, fit two weights to minimize

```text
Σ w × [realized net − M − a(R − M) − b(T − M)]² + 3,600 × (a² + b²)
a ≥ 0, b ≥ 0, a + b ≤ 1
```

The current forecast is M + a(R − M) + b(T − M), using the newest available fit. Any weight left over goes to the prior plan mean. If both weights vanish the forecast may still be negative or positive.

The primary policy compares the highest forecast to zero, the value assigned to staying flat. Exact ties with cash stay flat. The forced ranking diagnostic chooses the highest plan even if all six forecasts are negative. It may still wait without filling. A separate comparison forces a choice between touch and a 30-second delay. Each account applies the same capital and position limits. The forecasts value individual plans and omit the opportunity cost of tying up the account during a watch.

Run `python -m unittest tests.test_m6_learn` with the research dependencies. The synthetic tests cover temporal isolation, nonlinear effects, sparse fills, calendar weights, calibration constraints and replay of individual contacts.

## How to check every forecast

With the research and archive dependencies and private annual prediction tables under `artifacts/m6panels`, run `python -m tools.m6_accuracy` for separate development and validation comparisons. Add `--final` to inspect only the 2025–26 comparison after the freeze. The [diagnostic](../tools/m6_accuracy.py) reads stored forecasts without retraining or changing decisions.

Each resolved contact has one vote per plan. The error comparison subtracts the learner’s mean squared error from the corresponding historical mean forecast’s error. **Positive values indicate improvement**, in dollars squared. The adjustment slope regresses realized net minus M on the calibrated forecast minus M through zero. A constant zero adjustment gives an undefined slope. Positive forecast counts include all contacts, even if the payoff is missing.

The ranking comparison also checks whether following the calibrated forecasts would have earned more per contact than following the historical means. Both rules either always pick a plan or can take cash at zero. A missing selected outcome excludes that pair after selection. These outcomes can overlap, so adding them together would overstate what one account could earn.

The pointwise 95% intervals use 5,000 paired resamples of whole calendar months with replacement, seed 6606. These intervals preserve dependence within months. They omit dependence across months, model refitting uncertainty, multiple comparisons and prior research on these years.
