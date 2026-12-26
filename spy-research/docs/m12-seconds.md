# Models 11 and 12 · What changes on one-second observations?

**Neither primary model opened a position on the partial one-second sample.** Across 651 first returns, Model 12 chose to wait 166 times and declined all of those rechecks. This leaves no direct test of MES execution for selected primary entries. The first comparison uses the control that always proposes the higher of the two immediate net forecasts, even when both are negative. It lost money under every price comparison. A later exploratory model produced two entries.

## Same clocks, different contracts

The [replay](../tools/m12_seconds.py) used the original 2026 fit without learning from the partial files. The account started with $30,000, used one MES and charged $3.72 per completed round trip. ES marks determined all decisions, stop hits, delays and account constraints. Only afterward did the check substitute MES transaction closes at the **exact** entry and exit seconds. It neither fills gaps from nearby trades nor changes a stop time in response to an MES price.

| First-return sample for the forced control | Trades | Net at source ES prices | Net at matched MES prices |
|---|---:|---:|---:|
| All one-second observations | 256 | −$1,703.57 | Incomplete |
| Both MES prices present | 233 | −$1,633.01 | −$1,653.01 |
| At least one MES price missing | 23 | −$70.56 | Unknown |

On the 233 matched positions, substituting MES prices reduced net by **$20.00**. Results improved on 65 trades, worsened on 72 and stayed the same on 96. The mean absolute difference was $0.92, with a maximum of $5.00. Of the 23 unmatched positions, 15 had only the entry price, six only the exit and two neither. Their ES results ranged from −$32.47 to +$55.03. Whether a market order would have filled at any of these transaction closes remains unknown.

## How often did the two feeds see the same opportunity?

The [source archive](m3-sources.md) contains parts of 23 dates from March 9 through April 16, 2026. One was a shortened session. The 22 full dates provided 425,244 ES observations before the scheduled close. Removing two [roll dates](m5-quality.md) left 385,246 ES observations, of which 335,521 had an exact MES counterpart. The converter had already removed March 16–20 for suspected mixed delivery months. These dates also appear in the main study.

For a comparable window, at each first return require both feeds' most recent ES marks to be at most ten seconds old and to have passed quality checks as of their own timestamps. This condition held for 339,695 clock seconds on 19 dates. Retain all later checks and outcomes of those first returns even if common coverage subsequently ends. Route each account again from the same starting balance.

| ES input in common windows | First returns | Forced trades | Net on all trades | Exact MES pairs | Net on pairs at source ES | Net on pairs at one-second ES | Net on pairs at MES |
|---|---:|---:|---:|---:|---:|---:|---:|
| One-second closes | 644 | 255 | −$1,888.60 | 232 | −$1,818.04 | −$1,818.04 | −$1,838.04 |
| Main snapshots | 668 | 329 | −$1,190.13 | 269 | −$1,136.93 | −$1,313.18 | −$1,305.68 |

Pair the earliest unused first returns within three seconds of one another, requiring the same date and approach direction. Just **345 pairs** qualified. Of these, 55 shared the exact second, 307 had pivot prices within one tick and 301 agreed on the higher-scoring side. This counts nearby first returns independently of account availability. The feeds can disagree about when an extreme formed, whether a price crossed a band and which return the account could act on.

The two main-feed valuation differences also have different sources. On 269 positions with both MES prices, substituting one-second ES prices alone reduced net by $176.25. Substituting MES for those one-second ES prices added $7.50. The largest discrepancy on one position arose on March 26. Keeping the recorded short's clocks fixed, one-second ES reduced the result by $88.75 and MES reduced it a further $1.25. The unpaired 60 main-feed trades lost $53.20 at snapshot prices. Neither the matched subset nor the short, unevenly observed calendar establishes an expected execution cost.

## Exploratory boosted model

After the empty primary screen, the [boosted version](../quant/m12_boost.py) chose to wait 433 times on the same 651 one-second first returns. Two later entries qualified. Both had MES transaction closes at the two recorded seconds.

| Session | Position and exit | Net at one-second ES | Net at MES |
|---|---|---:|---:|
| March 26, 2026 | Long, stop | −$52.47 | −$53.72 |
| April 7, 2026 | Short, time limit | −$2.47 | +$0.03 |
| **Both** | | **−$54.94** | **−$53.69** |

Only April 7 remained once both feeds had to qualify at the first return. In those common windows the main snapshots produced two entries on **different dates**, March 31 and April 8. Together they earned $27.56 at snapshot prices and $30.06 at the matched MES prices. These few observations cannot establish a trading advantage or a stable estimate of the effect of sampling frequency.

## Reproduce

With the private one-second and main arrays and the scored panels from the [shared study](m12-plan.md), run `python -m tools.m12_study --parts seconds`. The [aggregate results](../artifacts/model12/seconds.json) contain all three policy comparisons. The [exploratory replay](../tools/m12_extension.py) writes the [separate boosted estimates](../artifacts/model12/boost-seconds.json). Run `python -m unittest tests.test_m12_seconds` for [controlled checks](../tests/test_m12_seconds.py) of as-of coverage, one-to-one matching, missing prices, idle accounts and consistency with the recorded ES fills.
