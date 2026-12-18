# Model 6 · How Always rank retests ended

In 2021–23 the ordinary Always rank account earned **$136.25 gross** on retests and paid **$7,008.48** in modeled round-trip expenses, leaving **a $6,872.23 loss**. Always rank takes the highest forecast even when every forecast is negative. These figures describe only its retests after account limits.

Of 20,847 development attempts, 18,962 expired or became invalid, one cancelled and 1,884 closed. The [retest rule](m6-exit.md) follows renewed acceptance, protects beyond the pullback with risk capped at D, and targets twice D from entry. The deadline is 30 minutes from contact. Holding times below start at the delayed entry.

| Development exit | Closes | Gross USD | Net USD | Median hold |
| --- | ---: | ---: | ---: | ---: |
| Stop | 1,342 | −9,435.00 | −14,427.24 | 204 s |
| Target | 157 | +5,866.25 | +5,282.21 | 765 s |
| Deadline | 385 | +3,705.00 | +2,272.80 | 1,353 s |
| Gap | 0 | 0.00 | 0.00 | — |

## Same measures in each period

| Period | Closes | Stop / target / deadline / gap | Median hold | Gross USD | Net USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,884 | 1,342 / 157 / 385 / 0 | 367 s | +136.25 | −6,872.23 |
| 2024 | 627 | 441 / 46 / 139 / 1 | 367 s | −330.00 | −2,662.44 |
| 2025 through Dec 11, 2026 | 1,253 | 915 / 132 / 206 / 0 | 328 s | −747.50 | −5,408.66 |

| Period | Net winners | Mean win | Mean loss | Win rate | Break-even rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 441 | $18.13 | $10.30 | 23.4% | 36.2% |
| Validation | 147 | $16.10 | $10.48 | 23.4% | 39.4% |
| Final | 290 | $22.82 | $12.49 | 23.1% | 35.4% |

Break-even divides mean loss magnitude by the sum of mean win and mean loss magnitude. It holds the observed after-cost payoffs fixed. A different win rate could change both payoffs.

## How much loss lay beyond the initial stop?

Measure adverse fill distance from the recorded structural stop on every exit, including gaps, at $5 per point. An entry can already be through its stop. Cap each adverse amount at the actual gross loss to measure the portion of trading loss beyond the stop. The percentage uses the period’s net deficit as its denominator.

| Period | Worse fills | Raw adverse USD | Loss beyond stop | Share of deficit | Better fills on stop exits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 389 | 842.50 | $841.25 | 12.2% | $485.00 |
| Validation | 128 | 270.00 | $270.00 | 10.1% | $170.00 |
| Final | 310 | 928.75 | $907.50 | 16.8% | $361.25 |

All adverse overshoots occurred on stop exits. The sole gap closed flat before expenses. In development, better stop fills offset $485 of the $842.50 raw shortfall, leaving a signed shortfall of **$357.50**. Only $65 of gross loss exceeded the wider full-distance risk budget D.

The median stop delay was three seconds in every period. In development 17 stops took longer, including five worse fills totaling $13.75 of adverse distance. The ledger omits the trigger price, so it cannot separate crossing the stop between observations from movement during the delay. These are descriptive distances. A fill at the stop price was never guaranteed.

Run `python -m tools.m6_retest` from the repository root. The [standard-library diagnostic](../tools/m6_retest.py) reads the three existing compressed account ledgers and prints JSON. No trades were unresolved.
