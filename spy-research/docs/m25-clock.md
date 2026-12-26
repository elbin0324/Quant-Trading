# V25 · Does the closing move survive a change of price source?

**The signed closing move was negative in both dated contracts.** Across the 211 paired observations, the MES move summed to −1,041 ticks and the ES move to −1,051 ticks. This comparison uses the first trade in the 15:30 minute and the last trade in the 15:59 minute. It is a separate observation window. It cannot reconstruct the delayed stop, entry, quantity, or account return.

[Plan](m25-plan.md) · [Evidence](../artifacts/model25/clock.json) · [Calculation](../quant/m25_clock.py) · [Tests](../tests/test_m25_clock.py)

## Did the price signal agree with SPY?

The 1,264 eligible dates include four unchanged ES prices versus the previous close. Retain those as observations and exclude them from directional comparisons. On all 1,260 nonzero directions compare the ES sign with SPY's move from the immediately preceding session's 15:59 minute close to today's 15:28 minute close. The latter minute ends at 15:29 Eastern, at least 40 seconds before the decision. No later bar enters the sign.

The two signs agree **1,235 times**. SPY moves the other way on 24 dates and is unchanged once. Price agreement cannot establish a predictive relationship with the following half hour. The [historical SPY archive](sp-source.md) and [2026 extension](v1-bars.md) use minute-start labels. Cash distributions, the futures basis and different observation times can affect the comparison. The last minute close can differ from the auction price.

## Same expiry and same minute interval

The [Novak archive](m3-volume.md) supplies separate ES and MES contracts. Use the [earlier contract selection](m18-passive.md) from the largest ES volume on the prior observed session, then match MES by expiry. Choose neither instrument using today's final volume. Interpret the minute labels as UTC starts and convert to Eastern time with daylight saving. Hold the original snapshot-based direction fixed.

Of 259 archive dates, 213 have an eligible V25 observation and 212 have a nonzero signal. The archive ends before the needed marks on November 20, 2024, leaving 211 complete pairs. For each, multiply the price change in quarter-point ticks by the original ES sign. MES and ES differ 123 times. MES minus ES sums to +10 ticks with a mean absolute difference of 0.67 tick. The dated pair identifies the same expiry for this comparison. The [snapshot archive](m2-tape.md) omits a symbol month, so its contract cannot be established by this match.

## Same delayed observation times

Of the [36 familiar partial dates](m21-clock.md), 33 have V25 signals. For each delay, take the snapshot timestamps of its delayed entry and uninterrupted scheduled endpoint at or after the original decision plus 1,800 seconds. This endpoint ignores any intervening stop. Require the two exact ending seconds on the alternative tape. A missing date, interrupted path or missing endpoint receives no substitute. On 20 pilot dates the same calculation can compare MES with ES at the two seconds.

| Delay | Left minus right | Potential | Paired | Different | Signed left ticks | Signed right ticks | Mean absolute change |
|---|---|---:|---:|---:|---:|---:|---:|
| 6 s | Fine ES minus snapshot ES | 33 | 29 | 23 | −237 | −251 | 1.66 |
| 12 s | Fine ES minus snapshot ES | 33 | 28 | 23 | −224 | −229 | 1.68 |
| 6 s | MES minus ES, both fine | 20 | 16 | 4 | −4 | −1 | 0.31 |
| 12 s | MES minus ES, both fine | 20 | 16 | 9 | +7 | +11 | 0.63 |

The minute and second samples have different dates and definitions. They do not combine into a longer backtest. All comparisons use trade marks with no execution charges or account constraints. None establishes an available bid or offer.

## Reproduction

With the private tapes, pinned SPY files and derived V25 tables, run `python -m tools.m25_study clock --dated /path/to/tednovak.zip`. The [V18 selection table](../artifacts/model18/passive.csv.gz) supplies dates and expiries. The converter checks the private archive hashes. Published rows retain side, timing and tick changes. The verifier rechecks membership, original timestamps, sign consistency and aggregate arithmetic. Private observations are needed to independently reprice the comparison. Run `python -m unittest tests.test_m25_clock` for synthetic expiry, timing, interruption, missing-observation and integrity checks.
