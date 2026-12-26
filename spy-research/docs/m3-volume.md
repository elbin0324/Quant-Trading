# Model 3 ES volume and bar timing

The annual ES files cover both overnight and daytime trading from **January 2, 2019 through July 31, 2026** by session date. The strongest check is an exact volume match in **98.82%** of the paired minutes with separately obtained dated contracts in 2023–24. Contract selection differs near some rolls. The sampled Thinkorswim counter provides a noisier measure of activity when annual bars are unavailable.

## Sources and reproduction

* [AllenHegmann999, annual ES minute bars](https://github.com/AllenHegmann999/nq-futures-stats-research/tree/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/research/data/raw_15y) supplies eight files named `es_1min_YYYY.parquet` for 2019–26. The [source guide](https://github.com/AllenHegmann999/nq-futures-stats-research/blob/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/DATA.md) identifies UTC timestamps and leaves the ES adjustment method unverified. The files omit contract identifiers and the upstream feed. SHA-256 over the file bytes concatenated in ascending year order is `abcea3be1bd2ec623ff00297c846fba0fe9134b857960f2796f262f2ac21daf5`.
* [Ted Novak, 1m_ES_11-23, Kaggle version 1](https://www.kaggle.com/datasets/tednovak/1m-mes-11-23/versions/1) supplies `mes1123.csv` with ES, MES and calendar spreads. The ZIP SHA-256 is `ca8a16154450fbfc420dd4e0fe768869529a3fd3bbf7cb66af5ba34a965f2464`. The CSV SHA-256 is `ea7a375ecc2a8e0eba6238616d7e283aec744d9c4b02a38abf818fbb017cb924`. The listing gives no upstream vendor or bar timing convention.
* [The dated 2019 selection](m3-sources.md) supplies an earlier check. [The snapshot archive](m2-tape.md) provides the clock comparison and the activity proxy.

The annual repository provides no explicit data license and the Novak listing shows “Unknown.” Verify rights before use and keep source and converted records private. The two exports could share an upstream vendor. Agreement checks consistency without establishing independent exchange provenance.

Install the `research` and `archive` extras. Place the eight annual files in `data/es-annual/`. From the project root, create a fresh directory of session matrices.

```sh
python -m tools.m3_volume_check data/es-annual --out data/m3bars
```

Run optional checks against the ZIP, the dated 2019 selection and the aligned `data/m2/` and `data/m3aux/` files. Each optional input can be omitted separately. The tool prints JSON with hashes, counts, error measures and dates of large session differences. Check the hashes against those above.

```sh
python -m tools.m3_volume_check data/es-annual --dated data/tednovak.zip \
  --history data/m3_2019 --data data
```

## What a row means

Each `data/m3bars/YYYY-MM-DD.npy` is a sorted float64 matrix of minute, open, high, low, close and volume. Minute zero starts at 18:00 Eastern on the preceding calendar day, minute 930 at 09:30 and minute 1379 at 16:59. **Use minute m only after its end at session second 60 × (m + 1).** The exports cannot establish publication latency or the original revision history.

The converter interprets the raw date and time as UTC, converts to `America/New_York` with daylight saving, then assigns the weekday on which the session ends. It checks unique whole minutes, consistent high and low, positive quarter-point prices and positive integral volume. Of 2,674,501 input rows, eight fell in the 17:00–17:59 Eastern break. The remaining **2,674,493 minutes** form 1,960 sessions. Exactly 1,017 sessions have 1,380 bars. Historical breaks, holidays, quiet periods and missing data can shorten a session. Gaps stay empty. The converter preserves source prices across rolls and applies no adjustment.

## Dated contract checks

Novak's 1,091,440 rows span November 20, 2023 at 00:00 UTC through November 19, 2024 at 23:59 UTC. Keep the 478,924 quarterly ES outright rows, with one instrument ID per symbol, record type 33 and publisher 1. Check prices, volume and distinct symbol-minute pairs. Sum each symbol's volume over the entire observed Eastern session, including overnight hours. Select the largest total from the **previous observed session**, breaking ties alphabetically. The first session supplies only the ranking. Retain partial sessions at the edges. This leaves 353,709 bars for five contracts across 259 sessions. No substitute fills a gap in the chosen contract.

| Annual bars compared with | Paired minutes | Identical close | Identical volume | Volume correlation |
| --- | ---: | ---: | ---: | ---: |
| Dated 2019 ES | 346,791 | 341,146 (98.37%) | 340,544 (98.20%) | 0.9939 |
| Dated 2023–24 ES | 353,697 | 350,666 (99.14%) | 349,528 (98.82%) | 0.9979 |

The median absolute close difference reached five points on March 11, 2019, March 12, 2024 and September 17, 2024. All three fall near quarterly rolls. Similar closes elsewhere support using the published prices for local comparisons. A continuous series still cannot prove which contract traded, whether its historical selection was available in real time or whether earlier bars were revised. Treat session statistics as retrospective diagnostics only.

## Thinkorswim clock and activity

The [uploader's example capture code](https://github.com/brtnsmth/TOS-RTD-core) reads Excel RTD last prices. It gives no formula for the `/ES volume` field. The signed observations resemble changes in a cumulative counter. A single capture recorded +1,323,483 at 11:37:15 Eastern on March 8, 2024 and another recorded −3,284,167 at 18:00:02 on August 5, 2024. Such jumps make unconditional totals unreliable. Headerless weeks supply no labeled volume.

For the diagnostic, use only completed one-minute windows with at least 18 captures. Require no gap over six seconds between observations or to either boundary, a positive sum and every count present in [0, 50,000). Missing and negative values invalidate a minute. For the close, use the final recorded price strictly before the minute ends.

Across **2,155,870** eligible minutes with all three neighboring annual labels available, matching the same clock minute gives the closest correspondence. This supports treating the annual label as the start of the minute. The shifted comparisons serve only to check timing.

| Annual bar relative to snapshot minute | Close within one tick | Volume correlation |
| --- | ---: | ---: |
| Previous | 41.40% | 0.807 |
| Same | 85.35% | 0.933 |
| Next | 40.12% | 0.673 |

Of 2,228,448 paired snapshot and annual minutes, 2,160,080 pass the activity checks. Forty-nine sessions have a median absolute close difference of at least five points, including roll periods and known feed stalls. The following diagnostic restricts each paired minute to a close difference **under five points**. Five-minute blocks require five valid matched minutes. Compute absolute volume error divided by the reference volume for each row or block.

| Snapshot sum compared with | Pairs | Median error | 95th percentile | Volume correlation |
| --- | ---: | ---: | ---: | ---: |
| Annual, one minute | 2,103,457 | 3.47% | 36.34% | 0.947 |
| Annual, five minutes | 416,536 | 1.09% | 17.60% | 0.982 |
| Dated 2023–24, one minute | 335,686 | 3.47% | 44.87% | 0.940 |
| Dated 2023–24, five minutes | 65,942 | 1.30% | 22.21% | 0.980 |

The price screen removes some mismatches and can hide large errors. On all 341,112 activity-qualified Novak pairs before that screen, the 95th percentile error is 53.39%. A common time-of-day pattern can raise correlations. Treat the sampled sum as an activity proxy. None of these checks identifies aggressor direction, available depth, executable MES quotes or fills.

## Earlier daily and weekly prices

`quant.m3_daily.past(data, day)` returns immutable `(name, price, weight)` references for a target session date. It uses only session files whose date is strictly earlier. The latest such session supplies the high, low and last observed close. The preceding calendar week, Monday through Friday by session date, supplies a high and low from its available sessions. Each has weight 5. The prior close can differ from an exchange settlement. Missing weeks stay absent. If no earlier session exists or the latest is more than five calendar days old, all daily and weekly references are absent.

Use all observed closes, including shortened sessions, for 9-, 20-, 21-, 50-, 100- and 200-session simple and exponential moving averages. Both series first appear after the required number of previous closes. The first exponential value equals the corresponding simple average, followed by updates with coefficient 2/(N + 1). Each average has weight 2. Keep full precision until the level builder rounds to ticks. Missing sessions contribute no synthetic prices. Incomplete sessions can understate the range, and contract rolls can affect averages across many sessions.

The cache stores daily values as of each completed session and calendar-week extrema per archive directory. Restart the process after replacing archive files. Run `python -m unittest tests.test_m3_daily` to check date boundaries, warmup, missing history and cache isolation.
