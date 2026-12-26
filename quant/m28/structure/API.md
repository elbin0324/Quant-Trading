# Persistent zones

```python
from .. import structure

levels = {key: data[key] for key in structure.LEVELS if key in data}
z = structure.build(data["dates"], data["bars"], data["valid"], levels=levels)
events = structure.trace(
    data["dates"][:3],
    data["bars"][:3],
    data["valid"][:3],
    levels={k: v[:3] for k, v in levels.items()},
)
```

Optional static prior USD price vectors `LEVELS` contain sma20, sma50, sma200, premarket_high, premarket_low, each length D and NaN where unavailable. The first three are computed on previous daily closes. Premarket levels must be known before the opening print. Include the previous session in any replay window. All inputs follow CONTRACT.md. Python, NumPy and a C++17 compiler with shared library support are required. The library is built in a temporary directory on first use.

`build` returns float32 arrays indexed by day and minute of the completed bar. Invalid minutes and every minute after a data gap are zero. Only positive ATR rows have valid output. `trace` returns an event log for auditing selected days. The optional argument `shift=0.` displaces all new anchor prices by a fixed multiple of frozen ATR units as a control. Shifting also changes what can be reached, and is not a random experiment.

* `DIRECTIONAL` includes room, defense, memory, fatigue, rejection, acceptance, pullback, breakout, retest, interaction. Positive values denote the long orientation. Room is headroom up less headroom down, defense favors the stronger nearby supported side. Memory measures prior same-role rejections, fatigue favors the breach side on weaker defenses. Rejection and breakout measure current or recent signed response strength. Acceptance measures closes on the far side. Pullback describes a retreat toward a broken pivot. Retest identifies a hold or failure after a break. Interaction multiplies a fresh response by prior rejection quality.
* `UNSIGNED` includes contact, strength, freshness, repeat, cluster. Higher values indicate greater proximity, stronger response, more recent response, more previous tests, more families.
* `AUX` includes atr (one-minute dollar range), support/resistance (next barrier outside the band, zero if absent), pivot (price of the most salient anchor), width (half-width), direction (signed resolution), tests (earlier completed tests), status (0 idle, 1 pending, 2 rejection, 3 break, 4 held retest, 5 failed retest), anchor_id (unique within day) and audit columns. Do not train on raw IDs, prices or durations without an explicit transformation.

## Development controls

Before observing any returns, compare the same fixed 5-minute or 10-minute opportunity grid with and without all zone features, and with prior-test features dropped. Check displaced maps at +1 and −1 publication range separately if resources allow. The priors are geometric, not evidence that any sign is profitable. Panel-attribution work will use expanding calendar years, prior data only, and the team's execution economics for realized cash. Develop through 2021 only until informed otherwise.
