# V25 · What did the closing direction earn?

The [plan](m25-plan.md) isolates one closing interval per day on a repeatedly researched calendar. The [analysis](../quant/m25_stats.py) keeps three denominators separate. There were 1,482 scheduled dates, 1,264 usable decisions and 1,260 nonzero prior-close signals. Funding and the risk check reduced those counts further.

## Before funding

The `economics` section of the [results](../artifacts/model25/stats.json) measures dollar outcomes for one MES at sampled ES prices. `previous` follows the sign from the last regular close, `open` measures from the cash open, and `long` always buys. A tied sign places no order. The single-direction summaries average only priced active signals. The `joint` comparison includes ties as zero and requires known payoffs for all three policies. The prior-close and cash-open signs differed at 273 decisions, including any disagreement over abstaining.

The `uninterrupted` subset requires continuous observations from decision through the scheduled endpoint. It includes early stops. Its 1,259 prior-close entries at each delay permit the same price decomposition, including on paths where the stop fired first.

| Signed mean per uninterrupted, active prior-close signal | 6 seconds | 12 seconds |
|---|---:|---:|
| Decision to endpoint | −$3.100 | −$3.100 |
| Decision to actual entry | −$0.064 | −$0.123 |
| Entry to endpoint | −$3.036 | −$2.977 |
| Effect of the protective stop | +$1.605 | +$1.595 |
| Gross at the simulated exit | −$1.431 | −$1.382 |
| Net after the round trip | −$5.151 | −$7.602 |

Decision-to-entry movement is subtracted. A negative value means the delayed entry got a better price. The stop effect is actual gross minus the signed move from entry to the endpoint. The endpoint is a reference measured after the decision. Its availability cannot screen trade admission. On May 4, 2026, the single interrupted trade used a conditional recovery mark at 16:30:50 Eastern. It has no continuous endpoint. Including that sale brings the full active mean net to −$5.155 and −$7.607. There were 208 protective stop settlements at each delay.

## Continuously funded accounts

`full_static` uses a scheduled exit with a protective stop and **no profit cap**. The decision timestamp and delay assumptions are identical for the controls. The sign or the management instruction differs. Each funded account starts with $30,000 and carries its own balance across years.

| Timed one-contract book | 6 seconds | 12 seconds |
|---|---:|---:|
| Funded positions | 1,123 | 1,115 |
| Fraction of 1,264 usable decisions | 88.8% | 88.2% |
| Mean entries per scheduled date | 0.758 | 0.752 |
| Gross | −$1,660.00 | −$1,282.50 |
| Round-trip charges | $4,177.56 | $6,935.30 |
| Net | −$5,837.56 | −$8,217.80 |
| Net from 2025 | −$3,582.99 | −$4,029.42 |

The earlier target of at least one entry per scheduled date on average is infeasible with a single opportunity and missing or excluded sessions. `slot_fraction` is the fraction of usable decisions that led to an entry. It does not replace the scheduled-date denominator.

## Controls and risk

The [paired month procedure](m21-stats.md) uses 20,000 draws with seed 25025. One family contains all four comparisons at both delays. Each contrast is the primary net minus the reference net. The lower limits are in dollars per **scheduled date**. Missing required funded paths suppress the family's limits. A constant comparison cannot pass.

| Reference | 6s total difference | 6s lower limit | 12s total difference | 12s lower limit |
|---|---:|---:|---:|---:|
| Cash | −$5,837.56 | −$6.74 | −$8,217.80 | −$8.31 |
| Cash-open sign | −$532.44 | −$2.47 | −$214.94 | −$2.23 |
| Always long | +$404.88 | −$3.16 | +$1,156.13 | −$2.55 |
| Trailing exit | −$12.50 | −$0.22 | −$51.25 | −$0.28 |

The prior-close rule lost less than always buying. Neither earned a profit. Only 37 and 36 dates changed between the primary and trailing account at the two delays. The separate `matched` section reports the replacement management rule minus the original on fixed entry IDs. Thus `matched.comparisons.full_static` uses trailing minus timed, reversing the primary comparison's sign on the same positions.

The timed book with up to three contracts and a $240 position risk limit lost $9,975.33 and $9,993.46. The twelve-second book had no trades from 2025 because remaining capital constrained admission. Its zero recent return cannot establish stability. Scaled books can differ in exposure, selected dates and remaining capital.

The monthly calculation holds observed routes fixed and omits earlier strategy searches and dependence across months. These data identify neither the traded expiry nor executable MES quotes. No inference about dealer inventory follows from the return sign. Run `python -m unittest tests.test_m25_stats` with the research dependencies.
