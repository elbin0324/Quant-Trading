# SPY model review

**Decision — stay flat.** Choose SPY shares for research. Using the ETF and its own options gives strikes, trading levels and execution prices in the same units. ES and NQ futures provide broader market information. SPX is a cash index, and MES would require its own dated quotes, roll handling and fill study. All cash figures below are simulated USD on a unit of 100 SPY shares. This is a measurement convention. Short positions, account eligibility and required capital were never verified.

The [interactive review](../artifacts/spy/report.html) is included with the private ZIP. Open **Seconds** to inspect all 28 forecasts in the combined model. Click **Gamma exposure** to see the largest call and put concentrations change during the first usable date of each quarter. **Price action** shows each setup from breach through exit.

## Three separate simulations

| 2023–25 | Trades | 2023 | 2024 | 2025 | Total net | Double price friction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sweep, high-volume push and retest | 8 | −33.82 | +9.83 | +160.27 | +136.28 | +120.28 |
| Unsigned gamma, three-minute hold | 16 | −10.88 | 0.00 | +1,420.72 | +1,409.84 | +1,377.84 |
| Combined signals, one-minute hold | 28 | −100.72 | +15.84 | +805.79 | +720.91 | +664.91 |

Do not sum these strategies. They reuse the same 744 scheduled full sessions, often the same underlying moves. The first two SPY protocols were committed before scoring these SPY results. Earlier Nasdaq work had already explored the same years. The combined study was specified after inspecting the first two. Its numbers are exploratory. No strategy met the evidence standard for deployment.

**One session accounts for more than all the profit of each options strategy.** The three-minute model gained 1,649.73 and the one-minute model gained 1,066.21 on April 7, 2025. Excluding that session gives **−239.89** and **−345.30**, respectively. This is a diagnostic added after scoring. Both models traded that morning, so the two positive totals provide little independent support.

## The one-minute model

[Design and timing](sp-seconds-protocol.md) · [Forecast contributions](../artifacts/spy/seconds-explanations.csv) · [All policies](../artifacts/spy/seconds-trades.csv)

The model fits 46 coefficients plus an intercept on 105,017 labeled clocks in 2021–22. A regularized linear forecast lets us see exactly what each feature group contributed. Every 90 seconds, we ask whether the expected change over a delayed one-minute window covers the assumed cost and one additional dollar. The first eligible print must arrive within six seconds of each target. One future label was missing on the 159,591 eligible clocks across 693 observed dates. No selected trade missed either leg. Only **13 days** produced trades. That falls short of the desired frequency. Increasing turnover solely to fill a quota can multiply costs.

| Same decisions and costs | Forecast RMSE, bp | Trades | Net |
| --- | ---: | ---: | ---: |
| Predict no change | 3.59831 | 0 | 0.00 |
| SPY price, volume, levels and clock | 3.59674 | 8 | −580.78 |
| Add ES and NQ | 3.59803 | 11 | −471.25 |
| Add call and put open interest | 3.59883 | 18 | −775.92 |
| Add gamma concentrations and movement | 3.59825 | 28 | +720.91 |

The full model barely beats a zero forecast in raw error, while the SPY-only baseline has the lowest error. Adding gamma to the open-interest model reduces volatility-scaled squared error by 0.0000016. Its 95% block interval runs from −0.0000532 to +0.0000517. The best interpretation is that the available observations leave the improvement unresolved. Additional delay of three seconds on both simulated fills yields +1,002.19. Mean daily net has a 95% interval of **−0.36 to +3.21**. Calendar blocks allow dependence within months. They cannot create independent crisis episodes.

For example, at 10:15:30 Eastern on April 7 the price inputs contributed −1.92 bp, futures −2.42 bp, raw OI +3.13 bp and gamma −1.31 bp. Including the intercept the model forecast −2.51 bp. The simulated short lost **407.46** in a minute. The daily 100-dollar loss rule only blocks subsequent entries once realized daily net reaches the limit. It cannot cap loss on a position.

Implementation details for replication follow. At 10:05, the latest eligible minute starts at 10:03 and ends at 10:04. Use the same 10:03 minute from the preceding 20 full sessions for the volatility comparison. The age of the prior gamma surface is at least 60 seconds. The comparison to round strikes includes a roundness × basis control in the futures stage. The linear contribution table sums clipped standardized feature effects in the final fitted model. Refitting a reduced model can change the other slopes. These are different questions.

## What the strike levels add

[Gamma protocol](sp-gamma-protocol.md) · [Options archive](sp-chains.md) · [Source limitations](sp-options-data.md) · [Ledger](../artifacts/spy/gamma-trades.csv)

Training used 83,638 windows from 2015–19 and validation used 48,564 from 2020–22. Each of four nested forecasts averages ridge regression with 64 extremely randomized trees. On 50,552 common evaluation windows, the gamma version's error was 6.17898 bp. The price control scored 6.17912 and the constant-zero forecast scored 6.17668. Relative to raw open interest, the reduction in mean squared error was 0.00471 bp² with a 95% interval from −0.00454 to +0.01707. That includes zero. The daily net interval was −0.06 to +5.72. Sixteen completed trades across four months fall below the predeclared 50 trades and 18 months.

- The price control and gamma policy shared ten trades worth +1,610.90. The six additional gamma trades lost 201.06 and the three unique price trades lost 50.38. All five gamma trades on April 7 were shared. This post-hoc comparison includes any effects of different daily stops.
- The price control earned +1,560.52. Adding plain OI yielded +1,349.26. Subtracting put from call gamma as a dealer-sign scenario yielded +643.32. Open interest alone does not identify dealer inventory or the size and direction of hedges.
- Matching all 16 trades against a separate source of roughly three-second SPY last prices yielded +1,443.76. The two price sources broadly agree on the direction. Both lack bid and ask depth.
- A strike can become the largest even when the position count is unchanged. The model reprices lagged OI and implied volatility using the time remaining and SPY price. Reported OI changes use common series with current spot, time and IV held fixed. An IBKR snapshot is a separate observation of selected contracts.
- Daily books were absent for 16 exchange dates in 2025. Requiring both earlier full dates omits 32 test sessions. Historical daily snapshots have no publication history. Earlier suspicious OI jumps and a change toward more frequent same-day expiries can impair generalization. The comparison includes new interactions and OI changes as well as gamma, so it cannot establish a hedging mechanism.

The first gamma pass used independent month resampling for the daily net interval and a floating-point boundary at 7% moneyness. The reviewed implementation uses the specified three-month circular blocks, handles exact boundaries inclusively and verifies at least some common open interest coverage. The retained strike-expiry pair count increased by two. The primary trade count and reported net did not change. No trading parameter was tuned to improve the result.

## Price-action evidence

[Setup protocol](sp-protocol.md) · [Same-event comparison](sp-attribution.md) · [Minute audit](sp-source.md)

Of 730 first breaches of the prior full session's extremes, 194 closed back inside, 63 produced the required push, 25 passed the volume gate and eight survived a retest. The baseline was −159.50 on 28 development trades and −218.34 on ten validation trades. The test daily interval was −0.10 to +0.55. The interval after removing same-clock drift was −0.07 to +0.60. Independent SPY price snapshots yielded +100.47 across all eight. These small samples do not establish an advantage.

Fading every first breach lost 5,641.90. Replacing yesterday's range with successive half-hour levels generated 153 completed trades and lost 620.59. These are separate diagnostics. In the fixed-clock ridge comparison, adding volume worsened the forecast on average. The price path alone cannot establish whether a stop, a hedge or aggressive buying caused a reversal.

## Reproduce or inspect

Use Python 3.12. From the project root, install the research extra in a virtual environment. The ZIP contains derived results, model parameters, individual forecasts and charts. Source data are omitted. For the private local working copy, the inputs are under `data/`.

1. Read the [SPY bar audit](sp-source.md) and place the referenced compressed minute archive at `data/spy.csv.gz`.
2. Follow the [snapshot extraction guide](snapshots.md) for `data/spy-seconds.csv`, `data/es.csv` and `data/nq.csv`. They must match on every timestamp.
3. Follow the [daily option extraction guide](sp-chains.md) for `data/spy-options.csv.gz`. Compare the input hashes to `inputs_sha256` in the supplied results.
4. Run the commands below with a fresh output directory. The last command works on the included ZIP results without research dependencies or original market data.

```sh
python -m pip install -e ".[research,ibkr]"
python -m unittest discover -s tests -q
python -m quant.sp500 --data data --out runs/spy
python -m quant.sp_verify artifacts/spy
```

## Further evidence needed

Stay in observation mode. Use the [Canadian instrument guide](sp-markets.md), [read-only minute recorder](spy-ibkr.md), [setup monitor](sp-monitor.md), [option capture](spy-options-ibkr.md) and [wall comparison](sp-wall.md). These tools operate separately. The combined model currently runs on recorded inputs only. No code can route an order.

For a new evaluation, freeze the forecast and observation universe before any fresh period. Preserve timestamped consolidated SPY best bid and offer with sizes, synchronized dated futures, actual options observation times and revisions. The [quote checker](sp-quote-check.md) can reprice both trade ledgers from a supplied file. Evaluate observed spreads, fill delays, coverage, spread shocks, day concentration and realistic size. Keep the zero and SPY-only forecasts as controls. For an interpretation of hedging, use independently identified participant inventory and hedge trades. Without them only predictive associations are testable.
