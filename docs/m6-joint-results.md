# Model 6B · Testing everything in one account

**The integrated rule found no entry it expected to pay for after costs.** I tested whether one shared model could choose between touching a level, waiting, fading a rejection, fading a sweep, following a breakout and joining a retest. The follow-up uses the [same data](m6-results.md) the team had already examined. It is exploratory. No trading is enabled.

[See the combined test](../artifacts/model6/report.html#joint) · [Plan written before running 6B](m6-joint-plan.md) · [Fit and assumptions](m6-joint-fit.md) · [Reproduction](m6-run.md)

## What changed after the original model

Model 6 valued a watch before seeing the reaction. That made an infrequent losing setup look less costly than a frequent losing setup. The new question is what an order is worth **when the entry conditions actually occur**. A retest that never happens no longer gets a zero-dollar training example. An order that triggers and later cancels still earns zero.

One shared regression learns from all six setups. It combines 200 fields at contact with 54 additional inputs at the trigger and 12 interactions. Some inputs are constant or unavailable in parts of the history. At the trigger the engine can observe how long price stayed inside the band, whether a breakout came back, how far the latest candle pulled off its extreme, pressure from sampled volume, changes in NQ, RTY and VIX, and the latest eligible SPY map. The map requires two seconds of publication lag. Earlier bars, prior visits, the price zone and the risk scale remain frozen at contact. The 33 [path measurements](../quant/m6_reaction.py) use observations through the trigger only. Signed price movement times activity is an approximation to pressure.

On every trigger the engine checks the expected payoff of the associated entry **and its assigned exit together**. It takes the first affordable positive offer. Competing offers at that same second are ranked by forecast. An order clears outstanding setups. A fresh contact must occur after exit and cooldown. The portfolio never chooses a later signal ahead of an earlier one by looking into the future. The six setups share the same simulated USD 30,000, one MES limit, three-fill daily cap and loss limits. A separate control uses each plan’s historical mean.

## All signals, in time order

The 39,499 triggers in 2020 supplied initial history. Each January the fit used only earlier years. The driver removed all evaluation-year labels before fitting. The trigger detector uses ES marks, generally about three seconds apart. Stops and targets run between minute closes. No full-history executable MES quote feed was available.

| Period | First contacts | Entry signals | Best forecast | Joint trades | Prior mean trades |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 48,410 | 143,095 | −$0.40 | 0 | 0 |
| 2024 | 15,675 | 45,939 | −$0.86 | 0 | 0 |
| 2025 through Dec 11, 2026 | 34,939 | 105,909 | −$0.21 | 0 | 0 |

One contact can lead to several decisions. For example, an immediate fade can be unattractive, a breakout can later trigger, and a qualifying retest may follow. Forecasts for 294,943 triggers include 4,054 date and time combinations with competing signals. The 2025–26 top tenth by score within each year lost $3.46 per trigger versus $4.01 across all offers before account constraints. These overlapping observations are diagnostic. Yearly percentiles require the complete year, so they never enter the trading rule. The joint model's squared forecast error was slightly worse than the historical mean in all three periods.

## Did conservative estimates suppress an edge?

The fit moves the predicted adjustment halfway toward each setup’s historical mean. After seeing that all forecasts were negative, I replayed a sensitivity test retaining the full adjustment. That change leaves the same regression, costs, risk rules and entry threshold in place. The following accounts measure that one change. **This was an additional experiment after viewing results.** It cannot replace the original rule.

| Period | Trades | Gross | Trading costs | Net | Slower fills and higher costs |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 186 | +$133.75 | $691.92 | −$558.17 | −$1,118.17 |
| 2024 | 35 | −$211.25 | $130.20 | −$341.45 | −$403.95 |
| 2025–26 | 120 | +$478.75 | $446.40 | +$32.35 | −$711.40 |

Of the 120 latest trades, 41 used a fixed wait, 37 entered immediately, 21 followed breaks, 20 faded rejections and one followed a retest. None faded sweeps. The median hold was 9 minutes 24 seconds. The account traded on 80 of 484 scheduled dates, averaging **0.25 trades per day**, below the requested range of one to three. It gained $166.24 in 2025 and lost $133.89 in 2026. The 95% monthly bootstrap interval for net dollars per scheduled day ran from −$1.14 to +$1.28.

The apparent gain amounted to **$0.27 per trade**. It turned into −$277.74 without the best day, −$267.65 with an additional tick per fill, −$411.40 with doubled delays and −$711.40 with both changes. Summing net changes across the three separate accounts gives **−$867.27**. There is no evidence here to justify real execution.

## How to inspect the evidence

The [dashboard](../artifacts/model6/report.html#joint) shows all 341 ordinary diagnostic trades across the three period settings, including contact, signal and fill clocks. The [score files](../artifacts/model6/joint-scores-final.csv.gz) record each forecast, the historical mean and the realized net if taken independently. The [order ledger](../artifacts/model6/unshrunk-final.csv.gz) records the executed subset for four scenarios. The [summary](../artifacts/model6/joint-sensitivity.json) reports the sensitivity analysis separately from the [primary comparison](../artifacts/model6/joint.json).

Independent replay with the private event data matched all 294,943 offers and all 1,364 diagnostic orders across the four scenarios. The offline checker can recheck the published counts, scores and cash arithmetic without the source feed. These checks cannot establish that the recorded price was executable.

A stronger follow-up would use fresh, synchronized ES trades and MES bid/ask sizes to measure executable returns from a decision through actual order delay. The [short book sample](m6-data.md) illustrates why a contemporaneous price response can disappear by the time an order arrives. Collecting new observations requires separate authorization and data access. No broker connection was opened.
