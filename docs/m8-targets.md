# Model 8 · Did taking profits too early hurt?

## Protocol recorded before replaying alternative targets

This is exploratory. We have seen the primary Model 8 results, the [risk comparison](m8-risk.md) and the [deadline diagnostic](../artifacts/model8/current-losses.json). On 749 uninterrupted recent paths, holding to the original deadline with both barriers removed would have added $3,733.75 at fixed entries. Of that, $3,251.25 came from trades that had already won. The change on winners was −$545.00 in 2021–23 and +$728.75 in 2024. Those hypothetical exits also ignored risk limits and later trade conflicts.

Test a narrower question. Use the published Model 8 reaction signals and **keep the original stop**. Compare a target at 1×, 1.5× and 2× the original stop distance, plus no profit target. Round outward to the next quarter point. Keep one MES, the 90-minute clock and earlier session cutoff, cost screen, direction, order priority, latency and interruption rules fixed. Refit nothing. Report every variant without choosing a replacement.

Run ordinary and combined stress in 2021–23, 2024 and January 2025 through December 11, 2026. Start each account at $30,000. Limit planned risk including fees to $120 per trade and $300 plus realized session net. Suspend below $20,000. Reapply the one-position, fresh-contact, cooldown and window rules independently for each account. Require the base accounts to match published orders.

Separate the payoff change on all original entries from the effect of taking different entries. Count original profit-target exits that later become losses. Include idle scheduled dates for coverage and paired 95% whole-month intervals. Report unresolved orders, net, drawdown, stressed results and the effect of removing each account’s two best days. This follow-up cannot promote a trading rule.

## Replay results

**Taking profits later cut the recent loss, but all 24 accounts still lost money.** Removing the profit target increased recent gross earnings from −$568.75 to +$1,525.00. The 747 trades cost $2,778.84, leaving **−$1,253.84**. Removing the two best days, November 5, 2026 and June 5, 2026, leaves −$2,846.46. No variant reduced recent closed-trade drawdown below $3,000.

The following table shows net USD under ordinary and stressed conditions, in that order. Stress doubles the entry and barrier delays from six and three seconds to twelve and six, and raises round-trip cost from $3.72 to $6.22. All orders resolved.

| Target distance | 2021–23 | 2024 | 2025–26 |
| --- | ---: | ---: | ---: |
| 1× stop | −2,943.29 / −6,619.63 | −2,094.75 / −2,786.00 | −3,373.63 / −3,864.85 |
| 1.5× stop | −2,893.44 / −7,027.31 | −1,377.28 / −2,648.53 | −1,461.19 / −2,579.91 |
| 2× stop | −3,272.22 / −6,772.31 | −1,264.81 / −2,462.31 | −2,007.47 / −2,545.00 |
| No target | −3,247.25 / −7,492.34 | −1,549.84 / −2,652.34 | −1,253.84 / −1,713.87 |

### Why the deadline gain shrank

Keeping the original stops gave up the diagnostic’s $482.50 gain on stopped trades. The remaining $3,251.25 came from winners on uninterrupted paths. Once those trades also had to respect the original stop, and we included paths with interruptions, the gain on the 754 original entries fell to **$2,896.25**. Of 265 trades that originally reached their target, 139 improved and 124 worsened without it. Two were unchanged. Of the 124 that worsened, 47 became losses, including 30 stop exits.

Holding winners longer also changed the next opportunity. The uncapped account dropped 21 original entries and took 14 others, costing **$776.46**. That leaves a $2,119.79 net improvement over the original account. The result includes the effects of both cooldowns and realized session risk.

Every recent ordinary variant traded on the same 386 of 484 scheduled days (79.8%). The table separates the change on all original entries from the additional effect of different entries. All amounts are USD. The 95% intervals use 5,000 paired resamples of calendar months and measure daily improvement relative to the original target.

| Target | Trades | Drawdown | Same entries | Different entries | Daily change interval | Net without best two days |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1× | 754 | 4,227.69 | 0.00 | 0.00 | Reference | −3,863.81 |
| 1.5× | 752 | 3,113.97 | +1,891.25 | +21.19 | +0.17 to +7.79 | −2,178.87 |
| 2× | 751 | 3,719.06 | +1,811.25 | −445.09 | −3.96 to +9.57 | −2,810.12 |
| No target | 747 | 3,154.03 | +2,896.25 | −776.46 | −2.48 to +11.56 | −2,846.46 |

Only the 1.5× target’s recent ordinary interval excluded zero. Under stress its daily improvement interval spanned −$2.09 to +$7.55. Even under ordinary conditions it lost $781.16 in 2025 and $680.03 in 2026. These comparisons followed inspection of the same history and have no adjustment for trying multiple targets.

### Reproduce the comparison

The [replay](../tools/m8_targets.py) checked 95,535 published Model 8 offers. It simulated 10,358 qualifying signals using the same private `data/m2` ES snapshots as the [risk study](m8-risk.md). It verified all six base accounts against the published orders and checked that every original exit other than a profit target was unchanged on identical entries. The marks cannot establish executable MES fills.

The [aggregate results](../artifacts/model8/targets.json) include a SHA-256 digest of the protocol above through the end of the paragraph before “Replay results”, omitting trailing whitespace. The digest identifies that text. It cannot independently establish the time of the decision.

```sh
python -m unittest discover -s tests -p 'test_m8_targets.py'
python -m tools.m8_targets --output artifacts/model8/targets.json
```
