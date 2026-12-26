# V21 annual entry and management forecasts

The [study plan](m21-plan.md) separates two questions. At a level, does an earlier completed visit help choose a direction that pays for execution? After a favorable move, does tightening protection and extending the target help relative to keeping the original orders? [The learner](../quant/m21_learn.py) answers them on different clocks.

## Entering

At each unique session date and decision second, let `d` be the signed approach and `r` the planned stop distance in quarter-point ticks. One MES has `R = 1.25 r` dollars of planned movement to the stop. This unit excludes trading costs. It is known before the fill.

Both entry models use identical visits. BASE receives current geometry, lagged peer and volume context and the active reference levels. FULL adds the [event detector's](../quant/m21_events.py) memory fields. This comparison estimates the incremental value of those fields given current features. Current features can themselves contain traces of earlier activity.

From the ordinary six-second fixed-exit paths, let `L` and `S` be the gross dollar outcomes of a long and short respectively. The fitted targets are

```text
common       = (L + S) / (2R)
direction    = d (L − S) / (2R)
```

The common term can differ from zero because the two sides can exit at different times. A missing price on either side removes that pair from both training targets. Interrupted paths with observable settlements stay in. Every evaluation visit receives forecasts irrespective of later pricing.

Multiply each forecast by the current R to get `C` and `D` in dollars. Following the approach has predicted gross `C + D` and fading has `C − D`. Choose market side `d sign(D)` if `C + |D|` exceeds the ordinary $3.72 cost by more than the numerical tolerance of 1e−12 dollars. A directional tie always passes. The stress book retains these entry decisions and replays them with its own delays, charges and capital constraints.

## Managing the position

Every side reaching an actionable first +R contributes one state, including sides the entry model would reject. A touch must precede the stop and allow an instruction to arrive strictly before the ten-minute deadline. A jump through +2R is eligible when the manager can still act. The [path engine](../quant/m21_paths.py) exposes elapsed time, entry lag and slippage, gain, adverse excursion, path efficiency, recent movement and observation count up to that touch.

One manager shared by BASE and FULL uses these eight fields, the BASE vector and `side × d`. It predicts the **change** in ordinary net dollars from trailing instead of retaining fixed protection, divided by R. This paired target preserves the size of losses and gains. Both paths must have a price. The manager never receives later triggers or settlements. The management fit uses all eligible states, independent of the funding rules.

Apply the same manager to each scenario's own observed state. Multiply by R and switch to trailing only for a strictly positive predicted gain. Missing touch or no historical paired support gives a missing uplift and a fixed exit. An unfavorable forecast also retains the fixed exit. The runner changes profit and stop instructions. It cannot reverse a prior execution.

## Reconstruction and interpretation

Each annual fit uses available session dates from 2020 through the previous December. There are four entry regressions and one management regression per year. All use the frozen squared-loss boosting settings in the plan and a single fitting thread. The target normalization weights errors in small-R dollars more heavily than identical dollar errors on larger swings. Report both risk-unit and dollar accuracy. The entry rule estimates fixed-exit value. It does not anticipate the later management gain or charge for occupying the book.

`fit(events, paths)` returns 2021 and later scores and a JSON-compatible dictionary keyed by forecast year. Each fitted target includes its ordered features, training count, omitted count, first and latest training dates, intercept and 32 numeric trees. The code compares the exported predictions against scikit-learn. A manager without training support has counts and null dates only in addition to its feature order.

To replay without training or seeing future outcomes, use `predict_entry(events, fits)` or `predict(events, paths, fits)`. The latter requires one row per date, second, market side and delay with only the fields in `PREFIX`. Ordinary management fields start with `n_` and stress fields with `z_`. All exported forecast values are in dollars. Monetary columns supplied by the path engine are in cents.

`python -m unittest tests.test_m21_learn` checks chronological cutoffs, the memory comparison, stress-clock changes, unpriced labels, portable replay and input integrity using synthetic observations.

## What prevented more entries?

The [margin diagnostic](../quant/m21_margin.py) uses the saved FULL forecasts and paths. It keeps the original decision threshold and separates directional ties, forecasts at or below zero, positive forecasts up to the ordinary cost and approvals. These are overlapping hypothetical positions before occupancy and account restrictions. Reported means are dollars per one-MES opportunity, with the same clocks at both delays. Both fixed exits and the selected management outcome must be priced under both scenarios.

| Predicted gross | Visits | Paired | Mean prediction | Fixed gross, 6s | Switch gain, 6s | Net, 6s | Net, 12s |
|---|---:|---:|---:|---:|---:|---:|---:|
| At most zero | 27,852 | 27,851 | −0.073 | 0.107 | −0.065 | −3.678 | −6.182 |
| Positive through $3.72 | 74,079 | 74,078 | 0.230 | 0.005 | 0.045 | −3.670 | −6.182 |
| Above $3.72 | 84 | 84 | 4.744 | 5.938 | 1.265 | 3.482 | 11.087 |

There were no ties. All 84 approvals followed the approach, including 44 longs. They occurred on 40 dates. Their average stop distance was 64.43 ticks against 13.91 ticks in the positive but rejected group. Excluding interrupted observations from both delays leaves 83 and 74,025 paired visits in those two groups respectively.

For preferred market side `q` equal to +1 or −1 and observed fixed-exit outcomes `L,S`, the preferred gross equals `(L+S)/2 + q(L−S)/2`. The second term's mean splits into the product of the sample means of `q` and `(L−S)/2` and their population covariance. The output calls these `drift` and `timing`. These refer to the observed long/short payoff asymmetry. Each side may exit at a different time, and neither measure isolates market drift or establishes foresight.

In the positive but rejected group at six seconds, −$0.069 shared payoff and +$0.073 directional payoff nearly canceled. The signed movement from the decision to the entry mark averaged −$0.095. That movement precedes the simulated fill and contributes no booked cash. The data offer little support for the idea that a large favorable move was routinely being lost during the delay. No execution quotes are available here to test a faster strategy.
