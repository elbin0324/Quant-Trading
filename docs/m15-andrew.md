# V15 · What a SPY level call actually predicted

**Keep the distinction between a map and permission to trade.** Andrew Hiesinger sometimes identified a useful destination before the move. He also described conditional paths, changed his interpretation and sometimes explicitly declined the trade. A destination can be right while a stop, a time limit or a late entry makes the trade lose.

[Interactive case review](../artifacts/model15/report.html#calls) · [13 timestamped cases](../artifacts/model15/calls.json) · [Earlier review](m7-hiesinger.md) · [Independent options archive](m8-gex-research.md) · [Prospective comparison](m15-challenger.md)

## Read the original before the update

Times are Eastern, December 2026. The next full regular-session SPY minute is the earliest evidence used after each post. A minute range containing the level counts as a touch. A post does not supply an entry fill.

| Date | Published before the test | What followed |
|---|---|---|
| Dec 14 | [09:55:36](https://x.com/AndrewHiesinger/status/2132489691094041060) gave two ways out of 710. [10:00:09](https://x.com/AndrewHiesinger/status/2132490833836577068) favored 707 then 705. | From 709.16 at 10:01 SPY reached 711 before touching 707 at 11:32 and 705 at 11:46. A $1 adverse move would have been enough to invalidate a hypothetical short from that open. His entry is unknown. |
| Dec 15 | [09:51:48](https://x.com/AndrewHiesinger/status/2132851121639321910) watched for a failed retest of 700 from below, with negative exposure at 695. | The 09:52 bar opened at 699.74, reached 700.37 and closed at 699.74. SPY touched 695 at 10:13. This is the strongest example of the setup. The recovery above 700 matters to any stop rule. |
| Dec 15 | [12:15:56](https://x.com/AndrewHiesinger/status/2132887394026164366) linked losing 693 with a possible fast move to 690 and warned about lunch. | SPY touched 693 at 12:22. It traded as high as 696.07 after publication before reaching 690 at 15:55. A ten-minute rule and an afternoon destination answer different questions. |
| Dec 16 | [09:59:49](https://x.com/AndrewHiesinger/status/2133215527916933506) wanted a rejection of 690 with a possible 685 if selling persisted. | SPY tested 690 at 10:05. At [10:36:21](https://x.com/AndrewHiesinger/status/2133224722338836578) he acknowledged no rejection and now watched 687–688. It touched 688 at 11:10. It never reached 685 after the first post. Keep the failed condition and the update separate. |
| Dec 17 | [09:48:20](https://x.com/AndrewHiesinger/status/2133575023956730108) cited 705 support, possible resistance at 710, a second target of 715 and strong semiconductors. | SPY first reached 715 at 11:33. At [11:34:07](https://x.com/AndrewHiesinger/status/2133601646353784999) he declined to short against momentum. SPY later reached 719.23. This is evidence of a discretionary filter. It does not specify its exact rule. |
| Dec 18 | [10:10:11](https://x.com/AndrewHiesinger/status/2133942909670232510) expected range activity with 715 support and 721 resistance. | SPY opened the 10:11 minute at 718.935, exceeded 721 and closed above it in the 10:24 minute. Only **17 of 349** subsequent one-minute closes fell inside 715–721. The final regular minute closed near 727.31. The [10:25:45 put-selling update](https://x.com/AndrewHiesinger/status/2133946827313496564) was later than that first break. |

## How much did a later statement change the story?

On December 18 the first regular-session touch of 725 occurred at **11:02**. In the text we could verify, the [11:18:59 reply](https://x.com/AndrewHiesinger/status/2133960226420175262) mentioned a second resistance at 725 and no position. The [11:19:56 post](https://x.com/AndrewHiesinger/status/2133960463109247078) identified possible resistance around the largest absolute gamma exposure. Those statements could anticipate a subsequent response. They cannot establish a publicly forecast first touch. An earlier chart or a missing post could contain additional information.

At [14:08:03](https://x.com/AndrewHiesinger/status/2134002771791954363) he expected price to stay near 725 for a while and [updated the observation](https://x.com/AndrewHiesinger/status/2134005231763800543) at 14:17:49. Of the next 30 minute closes beginning at 14:09, zero were within $0.50, 14 within $1 and all 30 within $2. These are descriptive distances chosen for this review. He did not define the tolerance. A backtest can manufacture an answer by choosing the band afterward. No magnet strategy was added.

## Evidence limits and what we kept

The direct profile was unavailable. We located public IDs and checked 71 individual embeds against [X's oEmbed service](https://publish.x.com/oembed) for author and post URL. The 13 selected SPY posts and replies illustrate five days. They are incomplete, dependent within a day and selected with knowledge of outcomes. A timestamp derived from the ID measures publication, with no allowance for follower delivery. Edits, missing posts, original charts and vendor revisions can change what was knowable. We cannot estimate his win rate or verify his options profits. No one-minute bar reveals queue order or executable option prices.

We obtained one-minute unadjusted regular-hours observations from [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/SPY?interval=1m&range=5d). Each day supplied 390 ordered bars. The first four sessions agreed exactly at four decimals with the archived V7 study. The chart displays changes sampled every five minutes. The table uses the minute data. The rolling URL changes over time. The [calculation](../tools/m15_calls.py) verifies the archived post identities and records response and price hashes. Raw feeds are excluded from the release.

[Prior independent analysis](m8-gex-research.md) found a large December 18 expiry at 700 before the December 15 post. It had only one eligible early snapshot. It could not verify exposure *building* at 695. The public archive held open interest constant through the observed intraday comparisons. Repricing can move a wall even if inventory is unchanged. A SPY strike also needs a contemporaneous conversion before comparison with dated ES futures.

We kept three **testable design ideas**. Record the central node and both neighbors before contact. Distinguish rejection from a break followed by a defended retest. Decline a trade when reaching the next node would leave too little room for recent movement and costs. The prospective runner takes independently supplied maps and uses the same trading rules in both arms. These are our test definitions. They do not recreate Andrew's private method. No social signals, option levels or post outcomes entered the V15 historical models.
