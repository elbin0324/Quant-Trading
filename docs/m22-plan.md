# V22 · Can a longer, exit-specific dollar forecast clear costs?

## Why follow up

The [first trial](m21-plan.md) preserved decision times and produced 102,015 evaluation visits. FULL preferred the approach direction on all 84 accepted offers. More than 72% of the candidate population had R of 12 ticks or $15. The ordinary round trip costs 24.8% of that amount. Even an optimistic bound giving each visit its year's strongest predicted return per dollar of risk could clear the fee on at most 675 of 1,482 dates. Earlier normalized loss, shrinkage, small price moves and the forecast target all matter. The ten-minute static exit timed out on about 59% of the evaluation paths at the ordinary delay. The joint learned manager underperformed always using the trailing rule in the one-unit book.

This design follows those findings. It is an exploratory comparison on familiar data. The plan precedes the new fits and outcomes. Do not treat V22 as an untouched holdout.

## What changes

Keep every V21 event, same mark, R, latency, fees, caps, scheduled dates, gap rules, one position, no quotas and prior-year refits. The original detector already reserves 1,845 seconds before scheduled breaks. Permit 1,800 seconds from contact with the same delayed initial stop at −1R. At +1R, always trail from the observed peak by 0.75R rounded upward to whole ticks, with a +3R objective. The current observed price can jump past a trigger. No target fill is guaranteed. All active exits wait the full delay. Closing the position on an observed calendar gap can supersede the scheduled hold.

Classifying an outcome and maximizing its monetary value are distinct tasks. Fit paired, direct ordinary gross-dollar targets from the deterministic trailing policy so the exit and entry value agree. Use the same histogram boosting specification as V21. **Core** estimates following and opposing the approach with all previous V21 full inputs. **Market** adds the actual approach and original pivot signs, rolling 30/90-minute drift, efficiency, range position and relative volatility, lagged volume context, and same-session pre-open and cash references with availability flags. Predict long and short gross dollars in market coordinates. This comparison changes both features and coordinate system. It cannot attribute any difference to a single variable. Use no future daily bar, overnight fill-in or knowledge of the later path. Accept the higher priced side on a non-tie above $3.72. Stress preserves decisions at $6.22 modeled cost and 12 seconds each way.

## How to challenge the result

The primary one-MES simulation uses Market with 30 minutes and deterministic trailing. Compare with cash, Core with 30 minutes, identical Market methodology independently refitted to the original ten-minute trailing payoffs, and a fixed −1R/+2R exit on the primary entry signals. Compare both delays in a single eight-contrast family, using the [same paired month analysis](m21-plan.md), under the same rules about unresolved capital. Keep idle dates. Report distributions, forecast loss in both units, support, risk and current-year performance. If the later study's default family seed differs, record it explicitly. No manual selection of a winning time limit.

Also compare sizing and one-unit +1R partial sales with up to three contracts under both $120 and $240 per-position caps. Use $30,000 starting capital, a $20,000 floor and $300 session loss allowance. A planned maximum cannot cap slippage. Test one-second sensitivity where recorded, keeping the coarse decision time fixed. No trade on the historical proxy establishes an executable MES quote. Keep the old methodology and both follow-ups available, even if all fail.
