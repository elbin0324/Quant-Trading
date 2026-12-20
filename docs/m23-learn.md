# V23 · Can a forecast reject weak responses?

The [range experiment](m23-plan.md) gives the mechanical rule the first decision. It selects continuation or rejection only after observing the response to a sweep. The [regression](../quant/m23_learn.py) can veto that side. It cannot reverse it or change when the order is sent.

## Annual training

The response is the observed gross dollar gain of one MES equivalent with six-second delays and deterministic trailing on the prescribed side. An unpriced outcome is omitted from training. A missing opposing-side price has no bearing on this label. Every evaluation setup gets the original mechanical instruction, regardless of route, overlap or later pricing.

Each January, standardize the 21 [setup features](../quant/m23_events.py) using only priced responses from completed earlier calendar years. Use each column's population standard deviation and a scale of one for constants. The intercept is the training mean gross payoff, also reported as a simple forecast benchmark. For standardized design Z, dollar response y and mean m, solve

```text
(Zᵀ Z + 200 I) β = Zᵀ (y − m)
predicted gross = m + zᵀ β
```

The penalty applies to the sum of squared errors and excludes the intercept. The cost gate accepts the rule side when predicted gross exceeds $3.72 plus 1e−12 dollars for numerical tolerance. The 12-second simulation uses the same decision with the higher modeled cost. A year with no training support has missing forecasts and the veto abstains. Neither book requires a minimum number of trades.

## Audit

`fit(events, paths)` returns scores and the annual parameters, including dates, counts, feature order and standardization. `full_side` is always the mechanical side. `base_side` is that side after the veto. `predicted_gross` and `prior_gross` are dollars per setup. All management flags specify deterministic trailing when applicable. `predict(events, fits)` and `verify(events, scores, fits)` need only information available at the decision and the saved models.

Across 2,804 evaluation signals the projected gross averaged $0.54, against −$0.22 observed before any capital or timing conflicts. For the 226 accepted by the veto, the forecasts averaged $5.41 versus −$1.71 observed. Ordinary dollar mean squared error was 916.67, higher than 905.49 for the training mean and 904.69 for zero. Selecting fewer signals did not establish a positive edge. These averages use all qualifying decision clocks, so they differ from cash in the one-position accounts.

`python -m unittest tests.test_m23_learn` checks a hand-computed coefficient, the cost boundary, annual cutoffs, unsupported years, opposite-side and stress independence, and replay without any outcome data.
