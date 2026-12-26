# V15 · What changes when the same tape is sampled less often?

**The detector found 83 eligible first visits on the available one-second ES closes and 38 when it observed only every third clock second.** Freezing the 38 visits and switching back to one-second prices changed 19 ordinary exit times. All 28 barriers seen by both versions in that comparison agreed on direction.

[Protocol](m15-cadence-plan.md) · [Coverage and forecasts](../artifacts/model15/cadence-coverage.json) · [Paired results](../artifacts/model15/cadence-compare.json) · [Visit records](../artifacts/model15/cadence.csv.gz)

## Detection and prediction

The pilot uses [partial ES and MES transaction data](m3-sources.md) from March 9 through April 16, 2026. The source lacks contract identifiers and omits many seconds. The converter excluded the suspected mixed-contract week. We excluded two roll dates from the 22 scheduled files. Both observation rules start from the same archive. The slower detector retains only actual ES closes whose session second is divisible by three. It never fills gaps.

After seeing the visit counts we checked how much observation time each detector had. Keeping 128,397 of 385,246 ES marks raised the number of gaps over ten seconds from 900 to 3,872. Each can force a new warmup. The full stream had **91.36 available hours** against **67.10 hours** on the slower stream, all of them shared. A second counts when at least 30 minutes 45 seconds remain and the latest ES mark is at most ten seconds old, passed the quality check when seen and has a usable range estimate. The slower stream also found fewer eligible visits per available hour, 0.57 against 0.91. The two streams cover different portions of the day.

Before excluding barriers already reached at arrival, the detectors found 84 and 39 first visits. One per stream was already resolved.

| Observation rule | First visits | Active dates | Break | Reject | Timeout | Unknown | Geometry accuracy | Forecast accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All available seconds | 83 | 18 | 29 | 37 | 17 | 0 | 62.1% | 59.1% |
| Every third second | 38 | 16 | 14 | 14 | 8 | 2 | 53.6% | 53.6% |
| Same 38 visits, all seconds afterward | 38 | 16 | 15 | 14 | 9 | 0 | 51.7% | 51.7% |

Accuracy is conditional on a crossing within ten minutes, with half credit for ties. The [bounded target](m15-learn-plan.md) also includes known timeouts. On all available seconds, the model's mean squared error on that target was 0.2049 against 0.2068 for geometry. The corresponding errors were 0.1961 against 0.1981 with every third second and 0.1980 against 0.2007 with the same visits followed at one second.

Only **17 pairs** shared the same date, approach, pivot price and pivot timestamps within two seconds. We required a unique match in each direction. None were ambiguous. Sixty-six one-second visits and 21 three-second visits had no such counterpart. Three pairs shared a visit timestamp, one shared the exact swing excursion and two shared the rounded barrier width. Sampling changes the pivot history, typical minute range, contact and available data. Near matches cannot isolate the effect of watching a position less often.

## What changed on the very same visits?

Keep the three-second detector's contacts, levels, geometry and forecasts. From each of those 38 arrivals observe every available ES close. A visit that the faster detector might have identified earlier still starts at the slower detector's time.

* On the 28 common crossings the one-second stream saw 17 earlier and 11 at the same second. The median lead among earlier hits was two seconds. Five led by more than two seconds. Eight other visits timed out on both paths. The two interrupted three-second paths became one break and one timeout. Both originally had a price for closing after a gap, despite an unknown barrier outcome.
* A mechanical order in the approaching direction on every visit provides a common financial comparison. In the one-second replay three barriers were reached by entry, against two on the slower path. Under ordinary assumptions 17 gross payoffs changed. The mean absolute change was **$3.62 per visit**, while offsetting changes totaled −$2.50. Aggregate ES gross fell from $118.75 to $116.25. After $3.72 per round trip the totals were −$22.61 and −$25.11. Under stress they were −$141.36 and −$96.36.
* On 37 pairs both MES trade closes existed at both paths' exact entry and exit seconds. Keeping those clocks and substituting MES prices gave +$11.11 and +$8.61 after costs. On the same 37 the ES gross totals were $125.00 and $123.75. One faster exit lacked a corresponding MES trade. No price was carried forward.

The fixed-visit results and the [longer minute check](m15-feed.md) measure different things. A one-second closing price can still miss a trade inside that second. The minute check sees highs and lows, uses a different archive and requires a long enough interval. Neither identifies the true sequence of exchange events.

## Did a model actually trade?

The frozen direct-dollar forecast approved **zero** visits. The barrier model approved two longs in each version, on March 23 and March 31. The independently detected pivots differed by one tick on March 23 and three ticks on March 31, so neither approval met the exact-price pairing rule.

| Two hypothetical approvals | Ordinary ES gross | Ordinary ES net | Stressed ES net | Ordinary MES net |
|---|---:|---:|---:|---:|
| All available seconds | $11.25 | +$3.81 | −$14.94 | +$5.06 |
| Every third second | $8.75 | +$1.31 | −$16.19 | +$2.56 |
| Same 38 visits, all seconds afterward | $10.00 | +$2.56 | −$16.19 | +$5.06 |

Ordinary execution waits six seconds on each leg. Stress waits twelve seconds and costs $6.22. These are proposal totals on two overlapping dates. No funded account was routed. Two cases cannot establish economic performance. The dates overlap earlier research, the sample is uneven and the transaction records lack executable quotes. A proper forward check would record synchronized dated contracts with full event order and receipt timestamps, then replay both observation rules using the same MES bid and ask series.

## Reproduce

Run the following from the project root with research dependencies. The first two commands use the published V15 files. The observation rules are called `one`, `three` and `locked`. The comparison file measures one-second minus three-second results. Its `origin_match` uses independently identified pivots. Its `fixed_visit` uses all locked visits. Ordinary and stressed execution appear under `n` and `z`.

```sh
python -m tools.m15_cadence
python -m tools.m15_cadence_compare
python -m unittest tests.test_m15_cadence tests.test_m15_cadence_compare
```

To rebuild the visits first run `python -m tools.m15_cadence --rebuild` with the private [one-second matrices](m3-sources.md), [minute context](m3-volume.md) and published 2026 fit. The commands rewrite their own derived outputs.
