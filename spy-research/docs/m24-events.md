# V24 · What was knowable at the first sweep?

The [V24 detector](../quant/m24_events.py) proposes an outward trade at the first eligible breach of each [V23 range](m23-events.md). If the account can fund it, the simulation commits at that clock and waits the full execution delay for a price. A later response can inform management of an exposed position. It cannot determine whether the earlier instruction existed.

[Decision rows](../artifacts/model24/events.csv.gz) · [Daily coverage](../artifacts/model24/coverage.json) · [Tests](../tests/test_m24_events.py)

Both detectors share the same frozen extremes, range estimate, B and R in ticks, interruption rules, sweep definition and 15:29:15 Eastern decision cutoff. V24 applies the quality check at the sweep only. Each high emits at most one upward instruction and each low at most one downward instruction. A neutral, missing, stale or late response leaves the entry in place. A later screen cannot restore an earlier disqualified sweep. A new interruption affects any existing exposure under the path rules.

The timestamps `s` and `sweep_s` agree, as do `mark` and `sweep_mark` in ticks. The prescribed side `rule` equals the outward direction `d`. The two quality columns carry the same sweep-time check. `current_atr` is the current range estimate in points. `atr_ticks` is the estimate frozen at range completion. Opening range takes priority over pre-open, then high over low, **at the sweep clock**. Post-breach features and later survival never enter this table.

At the subsequent [management review](m24-plan.md), freshness means an observed snapshot within 60–69 seconds after the breach and continuity under the path rules, including the 180-second freeze cutoff. The 30-second price-change screen applies at entry. A timely later snapshot can still show an unchanged price. Across both delays one eligible seed review had 51 seconds since the last price change and one evaluation review had 33 seconds. All other eligible reviews had a change within 30 seconds. The source cannot distinguish an active market at the same price from a delayed update.

| Stage | 2020 seed | 2021 through December 11, 2026 |
|---|---:|---:|
| Potential levels | 800 | 5,360 |
| Usable frozen levels | 682 | 5,260 |
| First breaches | 499 | 3,851 |
| Failed sweep checks | 1 | 2 |
| Losing simultaneous candidates | 10 | 104 |
| Unique outward decisions | 488 | 3,745 |
| Pre-open / opening | 256 / 232 | 1,951 / 1,794 |

The V24 evaluation has 941 more decisions than V23. Removing the response requirement retains 973 neutral cases, one late case and one failed response check before routing. Resolving collisions at the earlier clock removes 34 more candidates than V23 did. The entry times and sometimes the signs also differ, so comparing funded outcomes across versions combines changes in selection, timing, direction and management.

Independent private checks reconstructed the ranges, trimmed volatility, sweep clocks and sides for all 4,233 decisions. Replaying every sweep with later observations and unpublished bars removed matched all 8,637 compared rows across 1,494 dates, counting overlapping prefixes.

Run `python -m unittest tests.test_m24_events` for synthetic checks at the sweep, a later response in each direction, a missing tail, an interruption, a freeze, simultaneous levels and the cutoff. The [study runner](../tools/m24_study.py) uses the same source fingerprints as the previous versions.
