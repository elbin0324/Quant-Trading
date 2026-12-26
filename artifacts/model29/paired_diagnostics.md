# What changed in the SPY simulation

The reserved January 2025 through 18 December 2026 sample lost money under both policies. These are simulated outcomes. All later analysis describes the frozen positions, including losing trades. No rule was refitted to this period.

## Where the primary strategy lost its edge

Each trade starts with one risk unit, defined here as initial planned stop distance times filled shares. The averages below give each filled trade equal weight. They differ from net dollars because share counts and stop distances vary.

| Normal fills | 2015–21 | 2022–24 | 2025–26 |
|---|---:|---:|---:|
| Trades | 841 | 836 | 474 |
| Gross return per trade | 0.213 R | 0.161 R | 0.015 R |
| Fees and impact | 0.055 R | 0.052 R | 0.050 R |
| Net return per trade | 0.159 R | 0.110 R | −0.036 R |
| Protective stop hit | 46.8% | 48.9% | 48.7% |
| Net winners above 2 R | 13.7% | 12.8% | 8.6% |
| Contribution from those winners per trade | 0.427 R | 0.414 R | 0.306 R |

The decline in larger winners accounts for 0.109 R of the 0.145 R drop from 2022–24, about 75%. Stops were almost as frequent. The gross edge fell below costs. The 95% resampling interval for the mean net change spans −0.303 to +0.007 R per trade, so the size and persistence of the change remain uncertain. The 2022–24 period helped select the policy.

To separate who traded from how the trades performed, apply 2022–24 outcomes within comparable groups to the 2025–26 mix. Grouping by direction, time and stop width predicts **+0.120 R** with the recent mix. Actual performance was −0.036 R. Including whether the peer adjustment cleared the current charge, whether a level sat within one stop distance, and whether the last five candles pointed with the trade leaves 94.5% of older trades and 98.1% of recent trades in shared groups. On those trades, changed proportions explain −0.032 R and changed outcomes within groups explain −0.103 R. Some groups are small. These are descriptive comparisons, with no claim that the groups caused the change.

| Position profile | 2022–24 | 2025–26 |
|---|---:|---:|
| Decision before 11:30 ET | +$6,199 | +$2,396 |
| Decision at or after 13:30 ET | +$3,981 | −$2,709 |
| Peer adjustment lifted the chosen side over the current charge | +$5,052 | +$3,948 |
| Chosen side already exceeded the current charge | +$6,112 | −$5,261 |
| Focal level had earlier completed visits | +$1,436 | −$2,240 |

Rows overlap. The peer classification refers to the current vote alone. It leaves earlier confirmation and competing trade opportunities unchanged. It cannot estimate the effect of switching off peer data. The time and profile differences were examined after seeing the losses.

The nearest level below a proposed long or above a short is distinct from the level selected for its recency and proximity. Among recent trades with that nearest level inside one risk unit, 127 had last crossed the level and lost $1,386 in aggregate. The 72 with a recorded defense lost $1,029. The 107 with an idle or reset level earned $1,883, and 61 with a pending visit earned $796. Among all nearby levels, a close through the far edge within 15 minutes actually fell from 30.6% to 26.4%. That measurement includes the rest of the 15-minute interval after any earlier exit. The losses give little evidence of systematically more early level failures.

## What the failed-break challenger added

| Reserved account | Standard | Stressed |
|---|---:|---:|
| Primary | −$1,313.17 | −$2,327.28 |
| Combined | −$1,898.47 | −$2,661.27 |
| Change on shared trades | +$88.63 | −$16.10 |
| Added failed-break trades | −$665.32 | −$228.92 |
| Additional model trades | $0 | $0 |
| Lost net from displaced primary trades | −$8.61 | −$88.97 |
| **Combined minus primary** | **−$585.30** | **−$333.99** |
| Paired 95% resampling range | −$2,609 to +$1,606 | −$1,913 to +$1,559 |

The standard accounts shared 452 decision times, sides and exits. Of those, 343 used different share counts as balances diverged. The combined account took 125 additional failed-break trades, displacing 22 primary trades. Those 125 lost $243.25 before costs, with $100.92 impact and $321.15 fees. Across both accounts, the change in 2025 was −$1,479.76 and in 2026 through 18 December was +$894.46. Uncertainty uses 20,000 circular resamples of three-month blocks, paired by calendar month for the account contrast and independently sampled for the earlier versus recent per-trade comparison.

## First new trade in the reserved period

On 13 January 2025 the primary system stayed flat. At 10:15 ET, the challenger had the following information.

* The 30 bars starting from 09:35 through 10:04 defined a $575.775 to $577.525 range. Each minute contributes its open-close midpoint weighted by the minute's volume. This approximates where activity occurred.
* In the next five minutes, four midpoints and closes exceeded $577.525. Those minutes carried 326,341 of 435,478 shares, or 74.94%. In the last five, all midpoints and closes were back inside, with 407,908 shares. The closing price was $576.88.
* The distance back inside was $0.645. Relative to 40% of the $1.766 stop distance, that gives 0.913. Multiplying by 0.7494 gives 0.684, above the 0.60 threshold. Estimated costs were $0.0714 per share. The attempted move was upward, so the trade was short.

After the waiting interval the simulated account sold 51 shares at $576.61 at 10:16. It placed protection at $578.39. In the 10:40 minute the stop bought back at $578.40. The $91.29 price loss includes $1.02 of impact, and fees took the total loss to **$93.91**. Returning inside the range identified a reversal attempt. It could not establish that the price would keep falling.

## Reproduction

Run the following with the project environment and the full archived minute tape. The account directory must contain the saved normal and stress ledgers. The independent recent account and the longer history start with separate balances. History overlaps the other periods.

```sh
python -m quant.m29.attribution artifacts/model29 paired_all.json --tape /path/to/all.npz --stages pilot validation recent history
python -m quant.m29.level_profile artifacts/model29 /path/to/all.npz .
```

The first script checks every shared entry, stop and exit and reconciles both daily ledgers. The second links orders to their exact forecast records, reconstructs the stop-side level through the setup, then measures outcomes separately. It writes level_profile.csv.gz and level_profile.json.
