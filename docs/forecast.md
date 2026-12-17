# Three-minute MNQ forecast

The candidate `mnq-ridge-3m-v1` predicts the signed change in the next three
minutes, in ticks. The settings below were fixed before evaluating returns.
See the [research protocol](protocol.md) for the training splits, simulation
costs and acceptance criteria.

## Decision at a minute close

Write `p[t]` for the most recent completed close in ticks and `clip` for
clamping to the interval [−1, 1]. The first prediction uses closes 1 through
16 of the regular session. Each later prediction rolls forward one minute.
The four features appear in the same order as the saved weights.

| Feature | Calculation |
| --- | --- |
| Latest move, A | `clip((p[t] − p[t−1]) / 32)` |
| Previous four minutes | `clip((p[t−1] − p[t−5]) / 64)` |
| Earlier ten minutes | `clip((p[t−5] − p[t−15]) / 96)` |
| Reversal | `A × min(1, abs(D) / 64)` when `A × D < 0`, otherwise zero |

The displacement `D` is `p[t−1]` minus the mean of the 14 closes from
`p[t−15]` through `p[t−2]`. The reversal term lets the effect of the latest
move depend on how far the preceding close strayed from that mean.

The score is the dot product of the four features and weights. Omitting an
intercept ensures that reversing all price changes reverses the score.
The signal returns +1 at or above 10 ticks, −1 at or below −10 ticks and
zero otherwise, including during warmup. In the default bar simulation,
each side costs two ticks plus $0.61 in fees. At $0.50 per tick, that gives
6.44 ticks per round trip and a 3.56-tick buffer at the threshold. The
threshold stays fixed in cost stress tests.

## Estimation and replay

`quant.forecast.fit(days)` takes one list of consecutive integer minute
closes per session. The target is `p[t+3] − p[t]`, without clipping. Each
complete window has equal weight. A full 390-minute session gives 372
overlapping examples. A session with fewer than 19 observations supplies
none. The fit raises `ValueError` when there are no complete examples.

The coefficients minimize mean squared prediction error plus 0.01 times
the sum of squared coefficients. Using the mean keeps the penalty scale
constant across expanding training periods. The code accumulates exact
integer cross-products before scaling them and solving the four ridge
equations. The positive penalty keeps the system invertible even when
the inputs are flat or move together.

```python
import json
from quant.forecast import Forecast, fit

saved = json.dumps(fit(training_days).to_dict(), allow_nan=False)
model = Forecast.from_dict(json.loads(saved))
for day in unseen_days:
    signal = model.signal()
    sides = [signal.update(close_ticks) for close_ticks in day]
```

The saved object contains only the version and the four weights. Keep the
training cutoff, contract and data provenance alongside it. Loading checks
the schema, version and numeric bounds. It cannot verify the source of a
file or the order of training and test dates.

The caller must enforce the US regular-session calendar and minute
continuity because the model receives prices alone. Create a fresh signal
at every session start and after any gap. Never join days for fitting.
The signal also accepts fractional ticks for midpoint replay. An invalid
close clears the window and raises `ValueError`. Training and scoring
require absolute prices no greater than 2⁴⁷ ticks to keep sums of half-tick
prices within floating-point precision.

## Interpretation

The fitted change is a gross close-to-close estimate. Execution delay,
spread, slippage, stops and early exits can all change realized returns.
The buffer is a fixed decision rule with no statistical confidence
guarantee. Overlapping outcomes share observations and cannot be treated
as independent trials. Evaluate after-cost results on later untouched
sessions. Changing the inputs, penalty or threshold requires fresh validation.
