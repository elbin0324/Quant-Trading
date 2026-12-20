# V18 · Could a resting MES order earn enough at a range edge?

**Even assigning every profitable uncertain fill and skipping every losing one left a $333.97 loss at $2.47 per trade.** This result depends on charging one tick for the exit alongside $1.22 in fees. At fees alone, the same range of possible fills includes a gain. The recorded bars cannot tell us our actual queue position or executable exit price.

[Plan](m18-plan.md) · [Clock evidence](../artifacts/model18/passive.csv.gz) · [Bounds and daily counts](../artifacts/model18/passive.json) · [Entry and opportunity costs](m18-attribution.md) · [Economic mechanism](m18-principles.md)

## What makes a fill mandatory?

Consider a buy at 5,000. A transaction at 5,000 may leave our order behind another buyer. A transaction at 4,999.75 while our order is resting should require that buyer and our one lot to have filled first. This assumes continuous trading on one price-priority book and that our order would not alter the observed path. The calculation gives us 5,000 on a fill. It grants no price improvement. Reverse the inequalities for a sale.

At each half hour from 10:30 through 15:30 Eastern, use the preceding 30 completed MES bars with a one-minute publication buffer. For example, the 10:30 decision uses the bars starting at 09:59 through 10:28 inclusive. When the last close is strictly inside the range, choose a bid at the low or an offer at the high, whichever is nearer. An equal distance means no order.

* Freeze that side and price. To compare the edge with nearby prices, also calculate two separate orders on the same side, two ticks nearer and two ticks farther. Require the opening print to be above all three bids or below all three offers. Otherwise skip the whole comparison.
* Assume activation just after that print. The opening print itself cannot fill an order. Leave one lot active for five minutes, excluding the minute starting at the expiration time. A strict trade through the price forces one fill, an exact touch without a trade through permits one fill, and a miss earns zero. Under delayed activation, a trade through in the first minute alone permits a fill. A later trade through still forces a fill.
* Cancel any unfilled order. Mark a filled lot at the opening transaction 15 minutes after the original clock. These are independent hypothetical orders with no protective exit, portfolio competition or reinvestment. A last trade cannot guarantee a resting order was accepted or a closing order could trade there.

## How the range of cash outcomes is calculated

Let A denote total net dollars on mandatory fills. Among optional fills, W is the sum of positive net outcomes and L is the magnitude of the negative ones. The possible totals lie between A−L and A+W. The upper endpoint gives a hypothetical trader advance knowledge of which touches earn money. It is a bound on this sample under the assumptions above.

| Activation and cost | Mandatory fills | Optional fills | A | W | L | Net range |
|---|---:|---:|---:|---:|---:|---:|
| Immediate, $2.47 | 752 | 110 | −1,844.94 | 1,510.97 | 710.17 | −2,555.11 to −333.97 |
| Delayed, $2.47 | 720 | 142 | −2,337.15 | 2,076.72 | 783.71 | −3,120.86 to −260.43 |
| Immediate, $1.22 | 752 | 110 | −904.94 | 1,603.47 | 665.17 | −1,570.11 to +698.53 |
| Delayed, $1.22 | 720 | 142 | −1,437.15 | 2,200.47 | 729.96 | −2,167.11 to +763.32 |
| Immediate, $3.72 | 752 | 110 | −2,784.94 | 1,420.91 | 757.61 | −3,542.55 to −1,364.03 |
| Delayed, $3.72 | 720 | 142 | −3,237.15 | 1,956.63 | 841.12 | −4,078.27 to −1,280.52 |

An additional restriction illustrates adverse selection. Suppose the fraction of **profitable optional dollars** filled cannot exceed the fraction of losing optional dollars filled. Call these fractions u and v, with u ≤ v. Then A + uW − vL cannot exceed A + max(0, W−L). This upper endpoint is −$1,044.14 at $2.47 and +$33.36 at fees alone, for either activation assumption. This condition concerns dollar fractions. It does not follow from equal numbers of winning and losing fills.

### Does the precise edge matter?

| Price, immediate activation at $2.47 | Mandatory | Optional | No fill | Net range |
|---|---:|---:|---:|---:|
| Two ticks nearer | 980 | 111 | 1,088 | −2,654.55 to −964.57 |
| Range edge | 752 | 110 | 1,317 | −2,555.11 to −333.97 |
| Two ticks farther | 600 | 79 | 1,500 | −1,398.57 to +18.19 |

When all three orders fill, their equal-sized price offsets cancel in the difference between the edge and the average of its neighbors. Marginal trades determine the comparison. Subtract the neighbors' average upper endpoint from the edge's lower endpoint, and vice versa. This allows each hypothetical queue to vary separately. The result spans **−$2,081.92 to +$1,692.59**. The data leave the incremental value of this exact price unresolved.

## Coverage and activity

Use the [dated archive](m3-volume.md) and choose the MES expiry matching the previous observed session's ES volume leader, with alphabetical priority on ties. The first observed session sets the initial ranking. The 259 subsequent session dates run from November 21, 2023 through November 20, 2024. The last session contains only prior-evening data. The 11 clocks per session include shortened days. No other expiry fills in a missing observation.

Of 2,849 scheduled clocks, 57 lacked a complete reference range and seven lacked an opening transaction. One additional order on July 3 at 13:00 had no 13:15 exit mark. None of its three prices traded during the active interval, but the immediate-entry comparison required that mark. All 65 clocks are outside the shared calculation. There were no other active-window gaps.

Among the **2,784 supported clocks**, 49 closed on a range edge, 36 were tied and 520 failed the opening-price check. These 605 idle clocks earn zero. The 2,179 supported orders span 257 dates. The primary range of net dollars per supported clock is −$0.92 to −$0.12. [Whole-date resampling](m18-attribution.md) shows that the upper endpoint has substantial sampling uncertainty.

Across all 259 dates, counting supported orders, the immediate rule gives 150 dates with one to three mandatory fills. Filling every possible order gives 119 such dates. Allowing any combination of uncertain fills gives 116 to 153 dates in that band. For a date with m mandatory and a optional fills, the band is guaranteed when m ≥ 1 and m+a ≤ 3. It is possible when m ≤ 3 and m+a ≥ 1. This does not establish how often a funded strategy would trade.

## Reproduction

Use the research dependencies. The first command reads the public evidence. The optional archive rebuild also requires the archive dependencies and the pinned private ZIP.

```sh
python -m tools.m18_passive
python -m unittest tests.test_m18_passive
python -m tools.m18_passive --dated data/tednovak.zip
```

The column `s` is seconds since 18:00 Eastern on the prior date. The columns `first` and `later` hold the minimum for buys or maximum for sales in minute zero and minutes one through four, respectively. Gross columns show hypothetical dollars if filled. Count only the appropriate `must` or `may` assignments. Blank values reflect a skipped or unsupported calculation. The source and aggregation logic are in [the passive module](../quant/m18_passive.py).
