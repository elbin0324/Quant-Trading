# V15 · Did bad prices explain the losses?

**Changing price sources recovered little on V14's existing orders. The order of events inside V15 trades is much less certain.** A different archive showed an earlier barrier touch on 4,211 of the 20,468 first visits that contained enough market data for the check. The direction implied by the two records often agreed despite the timing difference.

[Endpoint results](../artifacts/model15/feed.json) · [Barrier results](../artifacts/model15/conflicts.json) · [Plan](m15-plan.md) · [Source provenance](m3-volume.md)

## How much does the price source change the money?

Take the [V14 ordinary account](m14-results.md) as recorded. Keep the orders, chosen sides, observed exit reasons, $5 per point and $3.72 round trip. For every settled order, move **both** prices to the next whole minute after their respective timestamps. An observation exactly on a minute moves forward 60 seconds. Use the first [ES snapshot](m2-tape.md) zero to six seconds after each boundary. Next, substitute the open from the alternate ES minute series at those same boundaries. This separates moving the clock from switching the source.

| Matched orders | Count | Original net | Later snapshots | Alternate ES opens | Change from switching sources |
|---|---:|---:|---:|---:|---:|
| 2021 through July 2026 | 1,652 | −$7,732.94 | −$8,304.19 | −$7,865.44 | +$438.75 |
| 2025 through July 2026 | 548 | −$2,783.56 | −$3,068.56 | −$2,972.31 | +$96.25 |
| Dated contract overlap | 168 | −$2,102.46 | −$2,174.96 | −$2,122.46 | +$52.50 |

The broad sample needed **$5.03 per trade** to break even at the later snapshot prices. Switching sources added $0.27 [+$0.11, +$0.41]. Moving the clock alone cost $0.35 [−$1.01, +$0.32]. The combined change was −$0.08 [−$0.74, +$0.57]. Absolute changes from switching sources had median $1.25, 95th percentile $7.50 and maximum $35. An individual trade can change substantially.

Of 1,876 settlements, 122 after July 31, 2026 lost $2,487.59 and lie outside the alternate archive. Another 102 earned $1,864.31 but would reach a trading break or close under the new clock. None of the remaining pairs lacked a mark or collapsed to a single minute. The cancellation and [unresolved January 2024 trade](m14-exits.md) remain separate. Rerouting, refitting and moving the actual stop triggers could change trades. This comparison prices the observed orders only.

### Does ES give misleading prices for a micro contract?

The [Novak archive](m3-volume.md) allows comparison by contract from November 21, 2023 through November 19, 2024. Use the previous observed session's ES quarterly volume leader, breaking ties alphabetically, and take the MES contract with that same expiry. Convert UTC to Eastern, treating the prior evening from 18:00 as part of the next session. On the 168 matching orders, dated ES opens gave **−$2,126.21** and dated MES opens **−$2,137.46**. The MES difference was −$0.07 per trade [−$0.22, +$0.07]. ES and MES opens were within a tick at 334 of 336 endpoints. Only 12 of 13 overlapping months had pairs.

A minute's opening trade can occur later than its label. The snapshot lag had a median of one second and maximum of three. Among 3,303 endpoints with adjacent minutes available, the same minute's ES open was within one tick of the snapshot 2,508 times, versus 423 for the previous minute and 588 for the next. This supports the chosen clock. Neither series provides executable bid and ask prices, and the annual ES file omits contract identifiers. The minute archives could share an upstream source.

### Why a cleaner-looking sample can make money

As a retrospective check, keep orders whose later snapshot and alternate ES open agreed within one tick. Agreement at the entry boundary alone left 1,216 original trades worth **−$5,198.52**. Requiring agreement at both ends left 978 worth **+$1,474.34**. Repricing those 978 from later snapshots to alternate opens added only $33.75.

The apparent improvement comes from selecting cases using information from the future. When the exit prices disagreed by more than one tick, 232 of 359 exits were stops (64.6%). When they agreed, 463 of 1,293 were stops (35.8%). Even the entry comparison uses prices after the original order. Neither comparison is a trading rule.

## Could the three-second tape miss a barrier?

As a separate follow-up we checked [V15 first visits](m15-learn-plan.md) against complete minutes in the alternate ES archive. At each pivot, round half the frozen excursion up to a tick and check both barriers. Take only minutes that **begin strictly after contact and end strictly before** the earlier of the first observed crossing and the ten-minute deadline. A high reaching the upper barrier or a low reaching the lower barrier conflicts with the sampled tape showing no crossing yet. No part of a contact or crossing minute can count.

| Earliest such minute compared with snapshots | First visits |
|---|---:|
| Same side reached earlier | 2,943 |
| Opposite side reached earlier | 450 |
| Barrier reached while snapshots timed out | 803 |
| Both sides touched in that minute, order unknown | 15 |
| No earlier touch visible in the checked minutes | 16,257 |
| Total checked | 20,468 |

The **20.57%** earlier-touch share [19.89%, 21.23%] covers 1,191 affected dates. The first conflicting minute ended a median 50 seconds before the sampled crossing or deadline. A full tick beyond either barrier appeared on 1,247 visits (6.09%). Requiring an entire minute strictly after the ordinary entry still gave 4,108 conflicts in 20,078 checks. From 2025 onward the original check found 1,364 in 6,483 (21.04%).

Of 30,364 evaluation first visits, 2,197 came after July 2026. In the covered period 160 had already crossed at contact, leaving 28,007 of the learner's 30,188 visits. Nine had interrupted execution, 378 crossed by the entry, 7,151 lacked a full interior minute and one lacked a required bar. The test therefore favors slower events. Among the 529 approvals from the barrier forecast, 381 could be checked and 79 showed an earlier touch. This count uses the same join as below, with the nonzero `hit_side` rows from `learn.csv.gz`.

A discrepancy can reflect a missed price between snapshots, a clock difference or a different contract. Earlier same-side touches can change timing without changing direction. A touch in an unobserved partial minute could precede every checked bar. These counts cannot establish a true reversal rate or a corrected return. We retained the original forecasts and account results.

**A decisive next check** would record dated ES and MES trades, executable quotes, exchange time and receipt time together. Generate the original watches on a full stream and a copy sampled every three seconds. Price both sets of decisions using the same MES quotes and delays. Keep watches that only one stream detects and report the outcomes of each funded account. This would help distinguish missed events from changes in execution prices.

## Reproduction

The intervals use 5,000 paired whole-month draws with seed 4017, recomputing ratios over matched observations. The broad archive covers 67 scheduled months, including 19 from 2025. These intervals hold the fitted models fixed.

Run the following with the research dependencies. The first two commands recalculate the summaries from published files.

```sh
python -m tools.m15_feed
python -m tools.m15_conflicts
python -m unittest tests.test_m15_feed
```

* Join `feed.csv.gz` to the V14 ledger's model and normal rows on date, s, d, stage and trigger. Each signed tick difference is relative to its original price. Add 1.25 × side × (exit difference − entry difference) to original net. Use `status` for broad pairs and `dated_status` for the subset.
* Join `conflicts.csv.gz` to the scored stage 1 rows in `timing.csv.gz` on date, s, d and stage. For matched rows each character of `trace` describes one interior minute. U marks upper, L lower, B both and a dot neither. The `deep_trace` field repeats the check one tick farther out.
* To regenerate from private archives, install the archive dependencies and reconstruct [data/m2](m2-tape.md) and [data/m3bars](m3-volume.md). Run `python -m tools.m15_feed --rebuild --dated data/tednovak.zip` with the pinned Novak ZIP and `python -m tools.m15_conflicts --rebuild` after recreating the timing panel. These commands replace their derived files.
