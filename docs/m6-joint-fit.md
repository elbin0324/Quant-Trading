# Model 6B · Estimating net value at the trigger

The [joint fit](../quant/m6_joint.py) answers one question at each observed trigger. What would submitting this plan now earn on one simulated MES after costs? Plans that never trigger supply no row. A cancellation after submission earns zero. A filled position without a known exit still receives a forecast but supplies no training outcome. The [experiment plan](m6-joint-plan.md) describes how one account handles overlapping offers.

## Training sample and inputs

Refit each January from earlier session dates only. Give each resolved offer weight 2^(−age in calendar days / 730), measured from the cutoff. No subsequent count of signals or fills affects that weight. The target `y` is ordinary net USD. Historical means include cancellations and retain the full size of gains and losses.

Use the `x_` contact predictors and `r_` measurements available through the trigger. Standardize each field using weighted training moments pooled across plans. Floor the standard deviation at 10⁻⁸ and clip to ±4. Add 12 products by crossing each of the following three reaction measurements with each of the four context fields.

| Group | Predictors |
| --- | --- |
| Reaction | ES move in ATR units (`r_move`), signed sampled activity share (`r_pressure`), net progress relative to path length (`r_efficiency`) |
| Context | Approach efficiency (`x_approach_eff`), zone strength (`x_strength`), relative volume (`x_vol_relative`), compression (`x_compression`) |

The products let the same reaction carry different weight depending on how price approached the level and the surrounding conditions. Form them after clipping, then subtract each plan’s own weighted training averages from all predictors, including products.

## One regression for all six plans

Let M be the plan’s weighted prior net mean and z the centered predictor vector. The direction sign s is +1 for break and retest, which follow the approach, and −1 for touch, delay, reject and sweep, which oppose it. A shared slope b estimates how conditions favor following versus opposing the approach. Each plan also has its own adjustment u. Stronger shrinkage on u lets less frequent plans borrow information from the rest.

```text
Minimize  Σ w [s(y − M) − z·(b + u_plan)]² + 12,000 ‖b‖² + 36,000 Σ ‖u_plan‖²
Forecast  M + 0.5 s z·(b + u_plan)
```

The fixed half adjustment reduces sensitivity to noisy differences from historical means. The fit builds one matrix of predictor cross-products per plan and places it into the shared and plan-specific blocks. For n rows and k predictors it stores a single n × k design and a 7k × 7k system, avoiding seven copies of every row. Forming the blocks takes O(nk²) work, followed by a dense linear solve.

Run `python -m unittest tests.test_m6_joint` with the research dependencies. The [synthetic tests](../tests/test_m6_joint.py) check equivalence to an explicitly expanded regression, sharing between opposing plans, row order, missing outcomes and the effect of replacing future labels or changing other test rows.
