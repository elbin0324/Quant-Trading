# V16 · What could a trader see at the first approach?

**The earlier price history was available often enough to test. It added little evidence of a tradable advantage.** Adding 18 ES measurements to the geometry model reduced mean squared error on the original early exits by 0.36 dollars squared [−1.07, +0.15 for the change]. The resulting error of 280.83 still exceeded 280.75 from always forecasting zero. The change in rejection probability error was smaller than 0.00001.

[Study plan](m16-plan.md) · [Measurement code](../quant/m16_structure.py) · [Published features](../artifacts/model16/structure.csv.gz) · [Paired tests](../artifacts/model16/stats.json)

## A matched population

Start from each [V15 initial visit](m15-learn-plan.md) still inside its two decision barriers. A high approached from below has direction d = +1. A low approached from above has d = −1. Use sampled ES marks up to and including the visit. Keep the original swing price P, reversal distance H and band radius. The nearest attainable half-distance B is H/2 rounded up to a quarter point. Every measurement has the same meaning on a reflected price path.

| Period | Visits | Dates | Earlier test | Earlier resolution | Any nearby reference | Round grid near |
|---|---:|---:|---:|---:|---:|---:|
| 2020 seed | 4,140 | 193 | 2,140 | 2,140 | 996 | 320 |
| 2021–Dec 11, 2026 | 30,188 | 1,335 | 15,198 | 15,188 | 7,274 | 2,336 |
| 2025 onward | 11,068 | 432 | 5,747 | 5,742 | 2,719 | 923 |

The rows can overlap. Earlier tests refer to the area around the current price P. There is no assumption that P had already been identified as a swing when those older prices traded.

## What entered the model?

All 18 fields use the prefix `h_` and are clipped to [−4, +4]. No future reaction, exit price, peer or separate bar archive enters these fields.

* **Nine recent-price fields.** Construct trailing candles over 1, 5 and 15 minutes ending at contact. Open at the latest sampled price at or before the requested start. Include both endpoints. The body is d times close minus open, scaled by the current typical minute range times the square root of elapsed minutes. The wick measurement is d times lower wick minus upper wick, divided by range with a one-tick floor. Add the five-minute range in the same units as its body. Compression is log₂ of the 15-minute range plus one tick divided by √3 times the five-minute range plus one tick, with the tick added before scaling. For the most recent five adjacent one-minute candles, average the four ratios of shared range to combined range. Two identical flat candles get one.
* **Five earlier-test fields.** End the lookback strictly before the original attack's origin. Use at most 90 minutes within one uninterrupted segment. Record the fraction of that time observed. For each mark set x = d × (price − P). Require separation to x ≤ −B followed by a return to x ≥ −band. Count the first observed ±B crossing from that return, including a jump on arrival. A new test requires a new separation. A pending test contributes to visits only. Record visit and resolution counts capped at four, the mean sign of all resolutions before count clipping and the last such sign. A break is +1 and a rejection −1. With no resolution both values are zero. The pivot's own retreat would be a built-in rejection, so the entire original attack and retreat are outside this history.
* **Four reference fields.** Count at most one match per family inside the pivot band. Compare the earlier lookback's extremes, the mean of the latest marks at or before the 20 whole-minute lags from the attack origin, and multiples of 25 ES points. Record round-number proximity separately. From the observed contact, find the nearest reference outside the pivot band strictly ahead and strictly behind in the approach direction. Measure both distances in H units with a maximum of four. A reference crossed in a jump can already lie behind the visit.

Of 15,188 evaluation visits with a resolved earlier test, 11,877 had most recently rejected and 3,311 had broken. These are conditional counts. A fresh attack on an old level requires a return toward that price, which can select earlier paths with reversals. Only 387 evaluation visits were near two reference families. None was near all three.

## Checks and limits

Run `python -m tools.m16_structure --check` with research dependencies to verify the source checksum, sorted one-to-one keys, feature ranges and round-number flags. The [builder](../tools/m16_structure.py) without `--check` needs private ES tapes. On the first and last dates with visits each year it rebuilt every row after cutting the tape at the corresponding contact. All 290 checks across 14 dates matched exactly. The [synthetic tests](../tests/test_m16_structure.py) also cover reflected paths, reentries, a resolution excluded exactly at the attack origin, later prices, interruptions and invalid joins. Run `python -m unittest tests.test_m16_structure`.

The measurements depend on the underlying sampling frequency. A wick can be missed or an apparent break can overshoot between observations. The [V15 cadence pilot](m15-cadence.md) demonstrates this limitation. Neither historical coincidence nor a count of old tests establishes liquidity at an observed price.
