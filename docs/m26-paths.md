# V26 · Overnight order timing

The [registered overnight study](m26-plan.md) follows the 01:30–03:30 Eastern interval of the conditional strategy in Table IX of [New York Fed Staff Report 917](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf). The prior session's classified NQ volume is a cross-market proxy for selling pressure. The archive supplies no corresponding long history of signed ES volume. Neither a favorable ES movement nor agreement with MES transaction marks verifies the overnight spread, displayed size or obtainable price.

## Order and exit

The first eligible observation from 01:30:00 through 01:30:09 supplies the [decision](../artifacts/model26/events.csv.gz). The two-hour horizon is valid only on those ten possible seconds, 27,000 through 27,009 on the session clock. Actual entry waits at least six or twelve seconds. The [shared engine](m21-paths.md) prices both market directions and both delays even on dates with a flat signal. Only the registered buy decisions can reach the funded account.

The [timed path](../artifacts/model26/timed.csv.gz) uses the same [protective stop convention as V25](m25-paths.md). It leaves the upside open and schedules liquidation 7,200 seconds after the decision. Observe the −R barrier from the entry mark. Submit a sale on the first breach only if its delayed arrival precedes the scheduled deadline. A stop command remains binding through any subsequent reversal. The separate trailing and partial alternatives use the original +R activation, ratcheting protection and +3R target. Their deadlines are identical.

On an uninterrupted path, the first observed endpoint at or after the deadline occurs between 03:30:00 and 03:30:18. The `endpoint_s` and `endpoint` columns retain that time and the tick price regardless of whether the stop closed the position earlier. An interruption through that endpoint makes both fields unavailable. The account keeps any earlier settled stop, handles interruption liquidation under the shared convention, and locks on an unresolved commitment. Frozen intervals can reflect either market inactivity or stale data. A fixed Eastern clock also does not align perfectly with European openings during weeks when the daylight saving dates differ.

## An interrupted proposal

On April 9, 2025, the long proposal had a 297-tick stop. A single contract required $374.97 at the ordinary delay or $377.47 under stress. The [funded accounts](m26-funding.md) rejected it before any order. The hypothetical paths below show why [the unrestricted gross result](m26-stats.md#why-check-the-entire-path) warrants caution.

The marks fell from 5,057.50 at 03:03:11 Eastern to 5,027.50 at 03:03:14. The 0.59% change exceeded the 0.5% threshold despite regular three-second spacing. The records cannot distinguish a sharp market move from a feed error. Both simulated sales used the first mark at or after the interruption plus the chosen delay.

| Delay | Entry time and ES mark | Conditional exit time and ES mark | Gross per MES |
|---|---|---|---:|
| 6 seconds | 01:30:06 at 4,906.25 | 03:03:20 at 5,027.50 | +$606.25 |
| 12 seconds | 01:30:12 at 4,903.00 | 03:03:26 at 5,018.50 | +$577.50 |

Neither path supports a clean comparison with the scheduled 03:30 mark. The other 523 long proposals together contributed −$117.50 and +$27.50 gross at the respective delays.

## Reproduction

[The synthetic tests](../tests/test_m26_paths.py) exercise the full horizon, including the latest clean endpoint, second-hour stops, unaltered control routes, zero signals, truncated data, interruptions and ledger reconciliation. The [price reconstruction](../quant/m25_paths.py) uses `convert(events, paths, traces, horizon=7200)`. The released [relative traces](../artifacts/model26/traces.json.gz) retain the observations needed to check delayed orders. Both sides remain available for independent checks. Opposite-side marks alone have no effect on cash.
