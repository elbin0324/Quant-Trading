# V15 · Can we trust the selection comparison?

**V13 and V14 still score in opposite directions when judged the same way.** Their ordinary accounts both lost money. A comparison that redistributes a day's approvals after seeing the whole day can produce either sign even when no decision has forecasting power.

[Results and intervals](../artifacts/model15/selection.json) · [Study plan](m15-plan.md) · [Calculation](../tools/m15_selection.py) · [Verification](m15-verify.md)

## Same opportunities, three ways to match

We reconstructed the [V13 activity screen](m13-challenge.md) and the [V14 profit threshold](m14-challenge.md) using the same 40,618 published reactions. Each model keeps its own preferred side at every opportunity, including passes. In each group of similar reactions with known outcomes, keep the actual number of approvals and allocate them at random. Each approval's expected payoff under this procedure is the group mean.

The table gives actual net minus that reassigned net in dollars per known approval, with 95% calendar-month intervals. All groups share a session date and a flag for 09:30 to before 16:00 Eastern. The first match also shares the observed reaction direction. The second shares the preferred side and planned stop band of 8–10, above 10 through 15 or above 15 through 20 points. The last imposes both.

| Model and period | Known approvals | Mean net | Reaction match | Side and stop match | Both matches |
|---|---:|---:|---:|---:|---:|
| V13, 2021–26 | 4,047 | −$0.91 | +$2.21 [+0.07, +4.32] | +$2.30 [+0.50, +4.04] | +$1.87 [+0.09, +3.56] |
| V14, 2021–26 | 4,846 | −$3.48 | −$2.53 [−5.49, +0.17] | −$4.78 [−7.74, −2.32] | −$5.05 [−7.84, −2.71] |
| V13, 2025–26 | 1,371 | −$2.26 | +$0.28 [−4.01, +4.67] | +$1.85 [−2.25, +6.03] | +$1.59 [−2.48, +5.63] |
| V14, 2025–26 | 1,704 | +$0.91 | −$6.83 [−11.77, −2.39] | −$10.01 [−14.79, −5.95] | −$10.81 [−15.27, −7.05] |

Matching choices change the size and uncertainty of the comparison. V14's full-sample reaction match includes zero in its interval. The V13 advantage weakens recently. These estimates compare different forecasts, directions and approval sets, so they cannot isolate the effect of changing the threshold. Neither row establishes an advantage from reversing a model.

## How the control can see earlier returns

Imagine two opportunities to buy each day, each paying an independent +1 or −1 with equal odds. Both fall in the same group. Pass the first and approve the second only if the first price move was up. This decision has zero expected gain.

On every day with an approval, the first move was +1. Randomly placing that day's one approval on either move gives the reassigned trade an expected gain of +0.5. The live rule scores −0.5 relative to this control. Approving only after a down move produces +0.5 instead, again with zero expected live gain.

We enumerated all four price paths. This example establishes a possible bias. Its size and sign in real data are unknown. Resampling months cannot remove information from later in the same session.

## Where did the positive recent approvals go?

V14's 1,704 ordinary approvals in 2025–26 averaged +$0.91 before account checks. Its 709 completed orders averaged −$5.97. The other 995 approvals account for the $6.88 gap between the two means.

| Ordinary V14 status in 2025–26 | Count | Mean net if taken separately | Contribution to gap |
|---|---:|---:|---:|
| Completed | 709 | −$5.97 | $0.00 |
| Already in an order or position | 781 | +$0.72 | +$3.07 |
| Insufficient remaining loss budget | 199 | +$26.39 | +$3.78 |
| Locked after interruption | 15 | −$2.14 | +$0.03 |

Each contribution equals the group's share of known approvals times its mean net less the completed-trade mean. These hypothetical trades can overlap. Some blocked payoffs describe multiple entries into the same price move. Only settlements in the account change its cash.

The difference was particularly large from August through December 11, 2026. The 323 approvals averaged +$4.41 and 122 fills averaged −$20.39. All 64 loss-budget declines came from eight November dates. Those proposals accounted for $16.17 of the $24.80 difference. Occupied orders contributed another $8.62 and interruptions $0.01. This concentration limits what we can infer about the disappearance of the minute volume data in August.

### Could removing the constraints recover those gains?

As a follow-up we matched orders with the existing V14 simulation that removes cash limits and still holds only one position. From August onward, the 64 declined proposals had a combined hypothetical gain of $3,918.17. The unrestricted account took 28 of them for $1,444.59 and displaced a $285.03 winner. It finished those months with 149 trades and a **$1,328.03 loss**.

Across the whole period, removing cash limits reduced ordinary losses from $8,356.22 to $6,506.63 and increased stressed losses from $9,999.83 to $10,439.19. These are sums of settled trades. Both accounts had an unpriceable January 19, 2024 exit. Later activity depends on provisionally carrying only known settlements. The V13 ordinary account completed 2,670 trades for a $5,113.65 loss.

## Reproduction

With the research dependencies installed, run `python -m unittest tests.test_m15_selection` and `python -m tools.m15_selection`. The study reads the V14 offers, summary and two ledgers. It replays the frozen order priority, budget, fees, delays and stops. It compares every submission with the corresponding published ledger. Both versions classify a still-occupied account before checking a later interruption. This updates the original V13 skip attribution without changing orders.

Cancellations count as known zero outcomes. An unknown chosen payoff is omitted from means and retained in counts. Of V14's 4,849 ordinary approvals, three had unknown outcomes, one submitted and two blocked by occupancy. Reassignments use all groups, including those where every opportunity was approved and reassignment has no effect. The output also shows the subset with both approvals and passes. The intervals use 5,000 paired calendar-month resamples, seed 4017, recalculating the pooled denominator. Groups supported in fewer than two months have no interval. The estimates hold the historical models fixed and use the same repeatedly studied data.
