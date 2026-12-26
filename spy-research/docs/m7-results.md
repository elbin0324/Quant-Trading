# Model 7 · Do level reactions pay after costs?

**Keep trading disabled.** The chosen rule averaged 1.69 trades per scheduled day in January 2025 through December 11, 2026. It lost **$3,626.68** on one simulated MES with a starting USD 30,000. The daily goal had two parts. Limit participation to one through three trades on active days and reach at least 80% of scheduled days each year. The 2025 result fell five active days short. The [exit comparison](#why-the-exits-matter) uncovered an interesting but fragile alternative.

[Dashboard](../artifacts/model7/report.html) · [Reproduce the study](m7-run.md) · [Six decisions explained](m7-explain.md) · [Separate analysis of X posts](m7-hiesinger.md)

## The previous failure and the rebuild

[Model 6C](m7-diagnosis.md) ranked candidates even when its own forecasts implied a loss. On the most recent 957 fills it forecast just $876.83 gross against $3,560.04 in costs. Only four fills had positive predicted net. The revised [decision rule](m7-plan.md) first requires estimated gross above $3.72. It also compares that margin with prior daily peaks in the same part of the trading day. Every candidate can lose to cash.

* **Where**. The [level map](m3-levels.md) uses ranges, prior prices, moving averages and VWAP where available. The radius is 20% of the trimmed 20-minute true range rounded to a tick, with a one-tick minimum. Overlapping levels are grouped by strength and source family. The [first-contact detector](../quant/m6_panel.py) uses zones scoring at least four and records the main price and nearby rivals. A recent visit suppresses a new nearby contact for eight minutes.
* **What happened**. A sweep returns through the zone before acceptance. A rejection holds back on the incoming side. A break holds beyond the far edge. A retest departs, returns inside the zone and holds beyond it again. A qualifying hold needs at least five observations spanning 18 seconds plus a minimum extension. See [the trigger definitions](m6-exit.md#how-a-reaction-qualifies). Model 7 chooses direction anew when the reaction qualifies.
* **What changed**. The inputs capture available candle shape, previous visits, approach, extensions, relative volume, pressure inferred from price changes and the reaction through the trigger. New measurements include ES, NQ, RTY and VIX dynamics over 60, 300, 1,800 and 5,400 seconds, session phase and [prior Cboe indicators](m7-research.md). The SPY options estimates are unsigned, with sparse 2026 coverage. We cannot observe the dealer’s book or reconstruct changing intraday signed gamma from these data.
* **How much to expect**. We compared a regularized linear model with 113 terms, a [96-tree model](m7-ml.md) using separate months for discovering splits and estimating leaf returns, and an equal blend. The full candidate schema contains 345 fields. Each model uses its specified subset or transformations. All four setups compete in one account. A fitted model forecasts the dollar outcome of a delayed long. A short reverses the gross under the primary symmetric exits.
* **When to act**. The simulation uses each new observed mark between minute closes. It waits at least six seconds for entry and three after a barrier trigger. Both barriers use six times the contact range bounded to 6–20 points. The account closes after at most 90 minutes of planned holding or sooner near the session break. Fills can arrive later. One position, one fill per time window and five minutes of cooldown apply. The [execution study](m7-exits.md) explains overshoots. Planned dollar risk limits cannot cap a realized loss.

## Frequency and dollars belong in the same account

2020 supplies initial training history. Annual fits stop at the previous September and use October–December for threshold calibration. We committed the [choice](m7-selection.json) before running 2024 and later for this model. Prior projects had already examined those years. Development, validation and final are separate accounts. All calendar statistics include idle dates.

| Period | Trades | Trades/day | Active days | Gross | Costs | Net | Net with higher costs and doubled delays |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,308 | 1.75 | 610/749 | $1,438.75 | $4,865.76 | −$3,427.01 | −$6,714.57 |
| 2024 | 417 | 1.67 | 207/249 | $1,753.75 | $1,551.24 | +$202.51 | −$691.24 |
| 2025–26 | 819 | 1.69 | 386/484 | −$580.00 | $3,046.68 | −$3,626.68 | −$4,901.65 |

| Year | No trades | One | Two | Three | Active | Net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 44 | 41 | 61 | 105 | 82.5% | −$750.66 |
| 2022 | 37 | 34 | 73 | 106 | 85.2% | −$2,685.06 |
| 2023 | 58 | 80 | 78 | 32 | 76.6% | +$8.71 |
| 2024 | 42 | 57 | 90 | 60 | 83.1% | +$202.51 |
| 2025 | 54 | 49 | 81 | 63 | 78.1% | −$1,610.50 |
| 2026 to Dec 11 | 44 | 52 | 56 | 85 | 81.4% | −$2,016.18 |

None met every development year's frequency goal. The predeclared fallback chose linear because it passed two years. Trees stayed in cash. The blend made 236 recent trades and lost $2,681.67. Of 98 recent idle sessions, 37 fell in the roll window, 14 lacked data, one had no qualifying trigger and 46 had triggers without fills. Of the 819 trades, 229 triggered before the cash open, 305 between 09:30 and 12:30 and 285 later. Median holding time was 42 minutes 8 seconds.

## What the evidence rules out

The linear model projected +$1,039.28 net. It captured only 49.45% of absolute movement in the favorable direction against 52.87% needed. A large dollar forecast frequently accompanied a wider stop. [Calibration](m7-calibration.md) shows why stronger scores did not translate into stronger direction. The [microstructure study](m7-micro.md) also found that much of a short-lived cross-market effect occurred before the entry arrived.

The final closed-trade drawdown was $3,874.27, above the $3,000 objective. The 95% interval on daily net was −$14.30 to −$0.59. A long-only account using the same opportunities and its own risk limits took 824 trades and lost $3,625.28. The paired daily advantage interval was −$7.98 to +$7.58. Holding all 819 fills fixed and flipping every side still lost $2,466.68. Higher costs alone lost $5,674.18. Slower fills alone lost $2,989.00. Of nine research tests, only order resolution passed.

## Why the exits matter

After seeing all primary results, we documented a [separate comparison](m7-followup.md). Fast halves both barriers and limits holding to ten minutes. Uncapped retains the original stop and deadline, removing the profit target. Adaptive uses fast exits for rejection and sweep, uncapped for break and retest. Reuse retains the primary scores. Refit learns the long and short payoffs separately for the new exit policy. All rows include subsequent changes in account availability.

| Exit and forecasts | 2021–23 net | 2024 net | 2025–26 net | Recent stress | Recent trades | Recent active days |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original refit | −$3,427.01 | +$202.51 | −$3,626.68 | −$4,901.65 | 819 | 79.8% |
| Fast reuse | −$4,309.15 | −$1,174.87 | −$2,353.82 | −$4,060.07 | 831 | 79.8% |
| Fast refit | −$1,202.65 | +$518.03 | −$104.87 | −$493.65 | 46 | 7.9% |
| Uncapped reuse | −$4,625.91 | −$391.27 | −$4,069.27 | −$5,306.77 | 816 | 79.8% |
| Uncapped refit | −$4,221.22 | −$453.79* | −$2,981.85 | −$3,931.94 | 855 | 81.4% |
| Adaptive reuse | −$4,308.23 | −$2,097.37 | −$3,591.41 | −$4,940.19 | 828 | 79.8% |
| Adaptive refit | −$1,477.29 | −$3,246.63 | +$1,885.93 | +$542.15 | 531 | 66.3% |

\* One January 19, 2024 order was unresolved for the uncapped refit in both scenarios. Both totals omit it. No other exploratory account had unresolved orders.

The adaptive refit earned $1,023.90 in 2025 and $862.03 in 2026. Breaks contributed $2,597.96 on 432 trades. The other 99 lost $712.03. The forecast changed which opportunities and directions the account took. The primary scores with the same exits still lost money.

**Two dates explain the entire recent gain.** November 5, 2026 earned $1,193.81 and October 10, 2025 earned $752.56. Excluding those dates leaves −$60.44 ordinary and −$1,431.72 stressed. This sensitivity check keeps all other orders fixed. The largest short captured a 230.50-point fall over 90 minutes on 1,797 ES snapshots. The largest gap between observations was four seconds. NQ and RTY also fell, but that date lacked a separate ES minute file and executable MES quotes. The 95% interval for ordinary daily net was −$5.36 to +$14.40. There is too little evidence to promote this rule.

## Data and next decision

The [main archive](m2-tape.md) has irregular Thinkorswim ES marks roughly three seconds apart. The simulator prices one MES at $5 per point on these marks. The available [2019 sample](m3-sources.md) is minute data. We excluded it from this seconds-based strategy. Full sessions run from the prior evening with scheduled breaks and exclusions. The [separate one-second check](m7-seconds.md) had 12 trades and lost $3.39 on ES marks. Its largest loss, $187.47, lacked matching MES prints on both legs. These data cannot establish fill quality or reliable intrabar extremes.

Keep the current policies offline. The most informative next experiment would collect prospective ES and MES quotes and timestamped exposure snapshots, then compare reaction forecasts with and without the exposure data on the same triggers. Lock level widths, holding time, invalidation and expected costs first. The later [X case study](m7-call-check.md) is separate from fitting.
