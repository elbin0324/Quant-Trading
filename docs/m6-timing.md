# Model 6 · What did waiting for rejection buy?

Waiting for a confirmed rejection reduced losses by **$2.413 per contact** in the final comparison. Trading less saved **$2.326** of that amount. The remaining $0.087 before expenses had a 95% interval from −$0.120 to +$0.312. The rejection plan still lost **$1.57 per contact** after expenses. A fixed 30-second wait made little difference.

## Same contacts, side and exit deadline

The [timing diagnostic](../tools/m6_timing.py) compares three [predefined plans](m6-exit.md) on each main-panel contact. All fade the incoming move with the same stop distance and a deadline ten minutes after contact. Touch submits immediately. Delay submits at the first fresh observation at least 30 seconds later. Reject waits up to four minutes for a sustained rejection. Each submission incurs the ordinary six-second entry delay. A triggered stop takes three seconds subject to the common deadline. A completed trade costs $3.72.

All amounts are USD for one simulated MES. The denominator includes contacts with no fill, which earn zero. All three paths resolved on every contact. Opportunities can overlap in time, so these averages describe individual decisions before account limits. The [account replay](../quant/m6_account.py) separately enforces capital, waiting, cooldown and session limits.

| Period | Contacts | Touch net per contact | Delay net per contact | Reject net per contact |
| --- | ---: | ---: | ---: | ---: |
| Development, 2021–23 | 48,410 | −3.86 | −3.87 | −1.34 |
| Validation, 2024 | 15,675 | −3.69 | −3.76 | −1.42 |
| Final, 2025 through Dec 11, 2026 | 34,939 | −3.98 | −4.02 | −1.57 |

Each cell below gives a paired net difference per contact and its 95% interval. Positive values favor the first plan named. The 30-second delay interval includes zero in every period.

| Period | Delay minus touch | Reject minus touch | Reject minus delay |
| --- | ---: | ---: | ---: |
| Development | −0.01 [−0.10, +0.09] | +2.52 [+2.40, +2.63] | +2.52 [+2.38, +2.66] |
| Validation | −0.08 [−0.20, +0.05] | +2.27 [+2.02, +2.53] | +2.35 [+2.11, +2.62] |
| Final | −0.04 [−0.19, +0.12] | +2.41 [+2.19, +2.65] | +2.45 [+2.31, +2.62] |

## Which trades disappeared?

In the final period, touch filled on 34,938 contacts and reject filled on 13,088. **Touch alone filled on 21,850.** Of those, 21,846 rejection watches expired or became invalid and four cancelled during data interruptions. Neither plan filled on the remaining contact.

Among the 21,850 touch-only fills, 7,983 made money before costs, 13,249 lost and 618 broke even. After expenses there were 6,749 winners and 15,101 losers. The table uses the **gross** amounts so expenses enter the arithmetic once. Each contribution uses all 34,939 contacts as its denominator.

| Source of the final reject minus touch difference | Sum across contacts | Per contact | 95% interval per contact |
| --- | ---: | ---: | ---: |
| Missed gross profits | −139,456.25 | −3.991 | [−4.456, −3.588] |
| Avoided gross losses | +243,652.50 | +6.974 | [+6.207, +7.817] |
| Saved round-trip expenses | +81,282.00 | +2.326 | [+2.299, +2.352] |
| **Touch alone filled** | **+185,478.25** | **+5.309** | **[+4.909, +5.753]** |
| Entry-price change when both filled | −106,457.50 | −3.047 | [−3.417, −2.713] |
| Exit-price change when both filled | +5,296.25 | +0.152 | [+0.078, +0.232] |
| **Both filled** | **−101,161.25** | **−2.895** | **[−3.227, −2.599]** |
| **Overall difference** | **+84,317.00** | **+2.413** | **[+2.190, +2.652]** |

The two subtotals add to the overall difference in cents. The displayed means are rounded. The dollar sums aggregate overlapping opportunities for this arithmetic only.

## What happened when both filled?

A rejection requires some favorable movement before the fade can enter. On the 13,088 final contacts where both plans filled, reject entered 100.7 seconds later on average. Its entry cost $8.13 per shared fill relative to touch. Different exits recovered $0.40. Both paid the same expenses. The resulting disadvantage was **$7.73 per shared fill**, with a 95% interval from $6.96 to $8.56.

| Period | Shared fills | Mean seconds later | Touch net per shared fill | Reject net per shared fill | Paired difference |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 17,494 | 101.5 | +2.67 | −3.72 | −6.38 |
| Validation | 5,692 | 99.7 | +2.11 | −3.90 | −6.01 |
| Final | 13,088 | 100.7 | +3.54 | −4.19 | −7.73 |

On 9,671 shared final fills both trades reached the same timed exit, leaving only the entry-price difference. Reject alone stopped out on 1,337 more. Touch alone stopped out on 75. Both hit stops on 1,998 and both exited on a gap on seven. A fixed stop distance places the stop at a different price after a different fill.

**The shared subset is known only afterward.** Its profitable immediate entries cannot be selected at contact by observing a later rejection. Comparing all matched contacts keeps those missed winners, avoided losses and expenses in the result. The [original selection](m6-plan.md) stays unchanged.

## Reproduction and uncertainty

Run `python -m tools.m6_timing` on the private main panels for development and validation. Add `--final` to include the final period. The script reads ordinary paths only. It rebuilds gross cents from prices, checks side and stop distance, and verifies the decomposition at every contact. For two fills, the entry term equals side × (second named plan’s entry − first named plan’s entry) × $5. The exit term reverses that price order. Both timed exits must agree. For one fill the difference is that trade’s net amount with the appropriate sign.

The script draws 5,000 samples of whole calendar months with replacement using seed 4017. Each plan and difference uses the same sampled months within a period. A draw divides summed dollars by the number of matched contacts in those months, or the specified subset for conditional averages. The intervals use the 2.5th and 97.5th percentiles. Development, validation and final have 36, 12 and 24 represented months. December 2026 ends at the archive cutoff. These descriptive intervals preserve within-month overlap and do not account for model selection or dependence across months.
