# V26 · Can a filtered overnight long pay its costs?

The [plan](m26-plan.md) fixes four references and two delays before replay. The [statistics](../quant/m26_stats.py) compare both the absolute net result and the dollars added by selection. The pressure input is classified NQ volume from the preceding session. The returns are sampled ES marks with a one-contract MES multiplier.

## What happened?

Of 1,482 scheduled dates, 930 had usable decision data, ending April 30, 2026. The prior NQ test selected 524. **The primary timed account lost money every evaluation year under both delays**, including the shorter observed period in 2026.

| One MES | 6 seconds | 12 seconds |
|---|---:|---:|
| Funded entries | 503 | 502 |
| Gross | −$452.50 | −$361.25 |
| Round-trip charges | $1,871.16 | $3,122.44 |
| Net | −$2,323.66 | −$3,483.69 |
| Net from 2025 | −$487.56 | −$805.06 |

The higher $240 allowance with up to three contracts and a timed exit lost $6,489.23 and $9,994.00. The partial sale and trailing alternative at that allowance lost $6,597.98 and $9,995.22. None of these accounts qualify the primary rule.

## Who enters?

* `full_static` buys when the previous classified NQ delta is strictly negative. It keeps a protective stop and a timed exit without a profit ceiling.
* `base_static` buys after an ES decline over the same previous hour and uses the same exit rule.
* `long_static` buys at every usable decision, including ties. It uses the same required data coverage.
* `full_dynamic` takes the NQ side with the alternative trailing exit. Cash stays flat.

Eligibility is determined before the overnight order. All policies use the same opportunity dates. Each continuously funded account can still reject trades based on risk and remaining capital. Price, volume and overnight changes refer to separate observations. The classified volume on this feed cannot identify signed ES flow.

## How to distinguish signal value from avoiding trades

In `economics`, single-group means use priced one-contract active proposals before capital checks. `nq` and `price` are the two selected sets. `long` includes every usable decision. `declined` shows the long payoff on dates skipped by the NQ test. Its mean can be negative even when the retained signals also lose money. The `joint` table uses all priced slots, assigning zero to abstentions. The sum of losses avoided minus gains missed on declines, divided by the paired count, equals `nq_minus_long`. This identity holds before funding only.

`uninterrupted` requires a continuous path through the two-hour deadline. On those same entries, gross equals the signed decision-to-endpoint move less the move before the fill plus the effect of the stop. The `stop_effect` measures actual gross minus the delayed fill-to-endpoint move. A gap with a later conditional settlement stays in the priced summaries even though the uninterrupted endpoint is unavailable.

The `admission` section uses funded positions. With one possible entry per date and no shorts, shared dates identify the same entry. Add the shared payout difference and dollars on NQ-only dates, then subtract the other account's dollars on its exclusive dates. That result equals the full funded contrast. It includes changes to admissions caused by earlier gains and losses. The separate `matched` analysis substitutes new exits on original position IDs without replaying admissions. For `matched.comparisons.full_static` the sign is trailing minus timed. In the primary comparison with `full_dynamic` the sign is timed minus trailing.

## Why check the entire path?

Before funding, the 524 selected proposals had gross totals of +$488.75 and +$605.00. One interrupted proposal on April 9, 2025 contributed +$606.25 and +$577.50. At 03:03:14 Eastern the sampled ES price fell 30 points from the preceding mark three seconds earlier, exceeding the 0.5% interruption threshold. Its simulated emergency exit at the next due mark cannot establish actual execution. The 297-tick stop required $374.97 or $377.47 for one contract, above both position limits. This can affect an unrestricted mean without ever contributing to either funded account.

Of those 524 entries, 506 had an uninterrupted endpoint. The other 18 include 17 gap settlements and one earlier stop. The table gives means in dollars per proposed long on the 506 intact paths.

| Component | 6 seconds | 12 seconds |
|---|---:|---:|
| Decision to endpoint | −$1.307 | −$1.307 |
| Decision to delayed fill | +$0.338 | +$0.282 |
| Fill to endpoint | −$1.645 | −$1.588 |
| Stop effect | +$1.529 | +$1.766 |
| Gross | −$0.116 | +$0.178 |
| Net | −$3.836 | −$6.042 |

## What counts as support?

`positive_net_both_delays` checks profit after modeled costs, `beats_active_controls_both_delays` checks differences from the three other funded rules, and `all_positive_lower` requires strictly positive simultaneous lower limits for all eight registered comparisons including cash. The [V21 method](m21-stats.md) uses 20,000 shared calendar-month draws with seed 26026 on paired daily outcomes. It withholds all primary limits if any required book has a missing commitment. Fixed-entry and higher-risk variants are descriptive.

| Reference | 6s total difference | 6s lower limit per date | 12s total difference | 12s lower limit per date |
|---|---:|---:|---:|---:|
| Cash | −$2,323.66 | −$3.144 | −$3,483.69 | −$3.922 |
| Previous ES decline | −$443.44 | −$1.560 | −$523.47 | −$1.601 |
| Always long | +$1,485.86 | −$0.314 | +$2,439.61 | +$0.298 |
| Trailing exit | −$56.25 | −$0.386 | −$133.75 | −$0.440 |

Only the delayed comparison against always buying has a positive lower limit. Every shared trade paid the same in those two books. The unconditional account added 388 trades at each delay. At twelve seconds, these extra trades lost $26.25 before costs and consumed $2,413.36 in round-trip charges. At six seconds the corresponding figures were $42.50 and $1,443.36. Avoiding them explains the entire relative advantage. The retained trades also lost money.

All scheduled dates count toward daily averages, including sessions without the observed inputs. No available data means no simulated order. Later dates with estimated flow cannot establish market inactivity. A single opportunity per eligible date cannot achieve one entry per scheduled date on average with these exclusions. The repeated use of history, unobserved contract mapping, assumed fills and possible dependence across months limit any future inference.

Run `python -m unittest tests.test_m26_stats` with the research dependencies. The tests include a case where avoiding trades beats all active alternatives and still loses money.
