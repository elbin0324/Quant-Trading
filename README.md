# SPY intraday research · V29

**To resume, open this repository in Codex and say `go`.** Read [HANDOFF.md](HANDOFF.md) for the current status, full team instructions in [AGENTS.md](AGENTS.md), and the proposed V30 experiment. The original local Git root is `/workspace/quant`.

**Simulation only. Both V29 policies failed the recent test.** On 489 full sessions from January 2025 through December 18, 2026 the primary lost $1,313.17 across 474 trades. Adding failed breaks lost $1,898.47 across 577 trades. Both started with USD 30,000. The positive 2018 onward history includes development dates. No strategy is approved for live use.

[Interactive report](artifacts/model29/report.html) · [PDF review](artifacts/model29/review.pdf) · [Why the policies failed](artifacts/model29/paired_diagnostics.md) · [Audit](artifacts/model29/independent/README.md) · [Checks and reproduction](docs/m29-reproduce.md)

The latest Git snapshot includes the V27–V29 study evidence and archived lab notes. The original workspace also holds the private data, older output folders and Python environment. Run `python3 tools/resume.py` to verify which inputs are available.

## Earlier MES research · V27

**Simulation only.** V27 evaluated waiting, direction, size and exits using the rest of the session. It lost $2,161.40 on 198 trades across 1,482 dates. The earlier claim that faster exits freed up all 442 additional V24 trades was wrong. In the comparison account, 62 were blocked by open positions and 380 by the equity floor.

[Replay each trade](artifacts/model27/report.html) · [What the model sees and how to reproduce it](docs/m27-results.md) · [Audit the 442 trades](docs/m27-origin.md) · [Design](docs/m27-plan.md)

The V27 ZIP includes the derived inputs and results for V23, V24 and V27. Previous releases include their respective dashboards. Git tracks source, tests and documentation.

## MES research · V21–26

**Simulation only. No strategy has qualified for live trading.** Six studies test swing memory, market context, range reactions, earlier entries with learned exits, closing continuation and overnight returns after selling in another market. The two primary strategies averaging one to three trades per scheduled day lost money in all 60 overlapping one-year windows. Sizing up made median losses larger.

[Open the dashboard](artifacts/model26/report.html) · [Read the findings](docs/m26-results.md) · [Compare risk windows](docs/m25-windows.md) · [Run and verify](docs/m26-run.md)

The full release ZIP includes generated evidence and interactive trade replays. The Git repository contains code, tests and the research plans. See the [data notes](docs/m2-tape.md) before interpreting the simulator. The underlying series is sampled ES with modeled MES economics. It cannot establish executable prices.

## V20 system review

**Offline only. No strategy has qualified for trading.** We found that the first-contact detector consumed its own level, missing seconds interrupted 147 of 203 non-overlapping tests on short ES samples, and the best historical result across both execution assumptions depended on 2022. V20 preserves the old account ledgers, separates packet and fill timing, and demonstrates how to retain repeat tests at nearby levels. The new tracker uses invented observations. No market return is claimed for it.

[Interactive report](artifacts/model20/report.html) · [Findings and proposed redesign](docs/m20-review.md) · [Run and verify](docs/m20-run.md) · [Review plan](docs/m20-plan.md)

- [One-second availability](docs/m20-eligibility.md) · [Rejection forecasts](artifacts/model20/forecasts.json) · [Selection uncertainty](artifacts/model20/selection.json) · [Historical timing](docs/m20-context.md)
- [Recorder safeguards](docs/m20-guard.md) · [Calendar](docs/m20-calendar.md) · [Signal history](docs/m20-journal.md) · [Repeat visits](docs/m20-levels.md)
- [Execution timing](docs/m20-execution.md) · [Economics](docs/m20-economics.md) · [Adverse moves](docs/m20-risk.md) · [Counterexamples](docs/m20-adversarial.md)

## V19 protected recovery prototype

**Offline research only. No strategy has passed.** The newest code waits through the first rejection of a price level, tests for a partial recovery and compares an ES signal with the same signal requiring confirmation from MES quotes. It includes a protective stop, target, deadline and simulated USD 30,000 account. V19 has been exercised only on invented quotes. Its returns and trade frequency on real markets are unknown.

[Interactive walkthrough and history](artifacts/model19/report.html) · [Whole-system review](docs/m19-review.md) · [Run and verify](docs/m19-run.md) · [Data, costs and research](docs/m19-data.md)

- [V19 plan](docs/m19-plan.md) · [One-second observations](docs/m19-stream.md) · [Decision](docs/m19-signal.md) · [Candle and level context](docs/m19-context.md) · [Fills](docs/m19-fill.md) · [Account](docs/m19-account.md)
- [V18 results](docs/m18-results.md) · A ten-minute hold earned $789.66 in a small pilot and lost $228.15 and $1,084.17 on two separate repeats. A passive-entry test lost money even with favorable queue selection under the primary exit cost.
- [V17 results](docs/m17-results.md) · Fixed-clock models and cross-market ETF inputs did not produce reliable direction. Additional trades concentrated in one year.
- [V16 results](docs/m16-results.md) · Boosted trees tested reactions, candles, volume, volatility and peer markets. Profits from widening the old target did not persist in recent years.

The ZIP includes derived evidence. Git tracks source and documentation. Keep raw data and recordings private.

# Model 15 · Can a level prediction survive the fill?

**Simulation only. Keep orders disabled.** A first-contact dollar forecast never cleared costs. A second model made 521 trades on a simulated $30,000 account and earned $840.63 in the base case. It lost $523.30 under stress and traded on only 203 of 1,482 sessions from 2021 through December 11, 2026. No trade quota or cap was used.

[Interactive report](artifacts/model15/report.html) · [Findings and losses](docs/m15-results.md) · [Run and verify](docs/m15-run.md) · [Audit scope](docs/m15-verify.md)

[Study design](docs/m15-plan.md) · [Level controls](docs/m15-levels.md) · [Timing](docs/m15-timing.md) · [Prediction and payoff](docs/m15-learn.md) · [Sampling](docs/m15-cadence.md) · [Feed quality](docs/m15-feed.md) · [Selection](docs/m15-selection.md) · [Randomization](docs/m15-stats.md)

[Andrew Hiesinger's SPY posts](docs/m15-andrew.md) informed a separate [prospective two-map replay](docs/m15-challenger.md). Its synthetic example verifies the mechanics only. No public call entered the historical forecast. The ZIP includes the derived results. The Git bundle contains the tracked source and documentation.

# Model 14 · Which direction pays after costs?

**Offline research only. Keep orders disabled.** The full V14 model lost $8,356.22 on 1,876 settled trades from 2021 through December 11, 2026. It required positive forecasts and used no daily trade quota or cap. It averaged 1.27 trades per day, with one to three on 46.6% of scheduled dates. A January 2024 data gap left one trade unpriced. A separate replay using an independent minute close still lost $8,339.94.

[Trade inspector](artifacts/model14/report.html) · [Results](docs/m14-results.md) · [Setup](docs/m14-run.md) · [Study design](docs/m14-plan.md) · [Independent verification](docs/m14-verify.md)

[Feature definitions](docs/m14-features.md) · [Directional model](docs/m14-learn.md) · [Forecast checks](docs/m14-challenge.md) · [Exits and missing prices](docs/m14-exits.md) · [Cboe volatility context](docs/m14-options.md) · [Continuation test](docs/m14-reaction-results.md)

The V14 ZIP contains the tracked code and documentation and the V13 and V14 dashboards and evidence. The separate Git bundle contains the complete local source history. The earlier release notes below refer to their own archives.

# Model 13 · Trading frequency and direction at S&P 500 futures levels

**Simulation only. Keep live orders disabled.** V13 took 2,670 trades on a USD 30,000 account from 2021 through December 11, 2026. It traded one to three times on 72% of scheduled days, with no daily quota or cap. The model lost $5,113.65. It often preferred a direction without expecting to cover costs. The alternative requiring a positive forecast lost $4,807.44 and averaged 0.74 trades per day in 2025–26.

[Interactive dashboard](artifacts/model13/report.html) · [Results and loss analysis](docs/m13-results.md) · [Setup and verification](docs/m13-run.md) · [Original design](docs/m13-plan.md) · [Independent replay](docs/m13-verify.md)

[Rejections, breakouts and retests](docs/m13-signal.md) · [Learning both sides](docs/m13-learn.md) · [Entry controls](docs/m13-challenge.md) · [Stops and targets](docs/m13-exits.md) · [One-second replay](docs/m13-seconds.md) · [Second direction model](docs/m13-prior-study.md)

The Model 13 ZIP includes the standalone dashboard, source, forecasts and simulation evidence. The Git bundle contains tracked source history. Earlier dashboards and results files accompany their respective releases.

# Model 12 · Machine learning at S&P 500 futures swing levels

**Simulation only.** The primary V12 made no trades. A separate boosted model made 81 trades and earned $346.18 after costs on USD 30,000 from 2021 through December 11, 2026. It lost $318.79 with slower execution and higher costs. Removing the two best base dates left a $122.69 loss. Neither version passed validation.

[Interactive dashboard](artifacts/model12/report.html) · [Results](docs/m12-results.md) · [Setup and verification](docs/m12-run.md) · [Original protocol](docs/m12-plan.md) · [Follow-up design](docs/m12-extension.md)

[V10 swing returns](docs/m12-swing.md) · [V11 direction and V12 waiting](docs/m12-learn.md) · [Volume, levels and peers](docs/m12-context.md) · [Timing comparison](docs/m12-challenge.md) · [Magnitude versus direction](docs/m12-magnitude.md) · [Execution and partial exits](docs/m12-execution.md) · [One-second sensitivity](docs/m12-seconds.md)

The Model 12 ZIP includes the source, dashboard, forecasts and audit data for Models 10–12. The Git bundle contains source history. Each earlier release has its own generated evidence. No order routing to a broker is enabled.

# Model 9 · Adaptive exits on S&P 500 futures

**Simulation only. Keep orders disabled.** A USD 30,000 three-contract account gained $3,183.96 over 169 simulated trades in 2022 through December 11, 2026. Removing its two best trades leaves a $1,743.72 loss. Four years lost money. The study uses sampled ES prices as a proxy for MES fills.

[Interactive dashboard](artifacts/model9/report.html) · [Results](docs/m9-results.md) · [Setup and verification](docs/m9-run.md) · [Design debate](docs/m9-debate.md) · [Independent audit](docs/m9-integrated-audit.md)

[Price and market state](docs/m9-state.md) · [Entry and exit learning](docs/m9-adapt.md) · [Three contracts](docs/m9-ladder.md) · [Moving stops](docs/m9-ratchet.md) · [No profit targets](docs/m9-protect.md) · [Position sizing](docs/m9-quantity.md) · [Stability](docs/m9-stability.md)

The current strategy has no trade-count cap, cooldown or activity target. The original one-contract study and its trading limits are preserved in the [historical comparison](docs/m9-core-results.md). The Model 9 ZIP includes the standalone HTML report and research evidence. The Git bundle contains the source history.

# Model 8 · S&P 500 futures reactions, losses and risk

**Research only. Keep live trading disabled.** From January 2025 through December 11, 2026 the primary simulation lost $3,373.63 on $30,000 at 1.56 trades per scheduled date. The most costly mistake was trading against rejections. More contracts amplified the losses. The optional gamma exposure inputs failed the adoption criteria.

[Results](docs/m8-results.md) · [Trade explorer](artifacts/model8/report.html) · [Run and verify](docs/m8-run.md) · [Team debate](docs/m8-debate.md) · [Study plan](docs/m8-plan.md)

[Why the model chose the wrong side](docs/m8-direction.md) · [Time of day](docs/m8-clock.md) · [Stop and size](docs/m8-risk.md) · [Profit targets](docs/m8-targets.md) · [Intraday GEX data](docs/m8-gex-research.md) · [Matched snapshots](docs/m8-snapshots.md)

The Model 8 ZIP includes the standalone dashboard and evidence files. The local Git history includes source and documentation. Each earlier release has its own generated outputs.

# Model 7 · S&P 500 futures level reactions

**Simulated only. Keep trading disabled.** On a USD 30,000 account the selected rule took 819 trades on 386 of 484 scheduled dates in 2025 through December 11, 2026. It lost $3,626.68. A setup-specific exit refit gained $1,885.93 over those dates, but lost $3,246.63 in 2024. Its two best days explain the entire recent gain.

[Results and exit comparisons](docs/m7-results.md) · [Interactive dashboard](artifacts/model7/report.html) · [Run and verify](docs/m7-run.md) · [Forecast calibration](docs/m7-calibration.md) · [Six worked decisions](docs/m7-explain.md)

[Andrew Hiesinger on X](docs/m7-hiesinger.md) · [Eleven price checks](docs/m7-call-check.md) · [Illustrated review](artifacts/model7/x-review.html)

The Model 7 ZIP includes these reports. Older releases have their own artifacts. The Git history contains source and documentation. No raw exchange files, user credentials or broker orders are included.

# Model 6C · Daily trade frequency

**Research simulation only. Trading disabled.** The model averaged 1.98 trades per scheduled session in 2025 through December 11, 2026. It took one to three on 419 of 484 dates. The account lost $4,368.79 after costs. The ranking uses gross returns. Requiring expected returns above the round-trip expense reduced activity to 37 trades and still lost $131.39.

[Daily dashboard](artifacts/model6c/report.html) · [Results and limits](docs/m6c-results.md) · [Run or verify](docs/m6c-run.md) · [Original plan](docs/m6c-plan.md)

The private 6C ZIP includes its own interactive report and portable fits. Earlier generated reports are available in their matching archives.

# Model 6 and 6B · S&P 500 futures

**Simulation only. Keep trading disabled.** The integrated system compared six setups in a single USD 30,000 account. The original model scored them at contact. The follow-up reassessed them when entries triggered, with more evidence about the reaction. Both stayed in cash during the final comparison. Giving the 6B estimates more weight produced 120 trades and +$32.35 in 2025 through December 11, 2026. Delayed execution and higher costs turned that into −$711.40. That additional test also lost money in every year from 2021 through 2024.

[Combined results](docs/m6-joint-results.md) · [Interactive replay](artifacts/model6/report.html#joint) · [Why the first decision failed](docs/m6-results.md) · [Run and verify](docs/m6-run.md) · [Score a contact](docs/m6-predict.md)

[Original design](docs/m6-plan.md) · [Level controls and put walls](docs/m6-levels.md) · [Learning](docs/m6-learn.md) · [Reaction model](docs/m6-joint-fit.md) · [Entry timing](docs/m6-timing.md) · [Stops and targets](docs/m6-retest.md) · [Seconds check](docs/m6-seconds.md) · [Order book evidence](docs/m6-data.md)

The ZIP includes the current dashboard and account records. The Git repository contains code and documentation. Older dashboard links require their own historical releases. No raw market archive or broker connection is included.

# Model 5 · S&P 500 futures

**Research simulation only. Trading disabled.** The original combination lost $2,290.26 on 408 simulated MES trades between January 2025 and December 11, 2026. The corrected training weights produced no entries. The strongest revised forecast was $0.91 gross against a $3.72 round trip. No rule qualified.

[Interactive review](artifacts/model5/report.html) · [What failed](docs/m5-results.md) · [Run or verify](docs/m5-run.md) · [Feature study](docs/m5-ablation.md) · [Exit comparison](docs/m5-fixed.md) · [Forecast accuracy](docs/m5-accuracy.md)

Model 5 compares following and fading the same observed level reaction. It learns from earlier visits, level competition, candle shape, volume and market context, including available options concentrations. It also trains on regular samples throughout the futures session. The main archive has irregular ES snapshots about three seconds apart. The $30,000 account simulates one MES contract at a time. The private ZIP includes the Model 5 and Model 4 reports. The source repository excludes generated reports and raw market data.

[Original plan](docs/m5-plan.md) · [Weight correction](docs/m5-revision.md) · [Decision record](docs/m5-selection.json) · [Level learner](docs/m5-structure.md) · [Market learner](docs/m5-market.md) · [Exits](docs/m5-exits.md) · [Feed checks](docs/m5-quality.md) · [Order book check](docs/m5-book.md)

# Model 4 · S&P 500 futures

**Research only. Keep trading disabled.** The frozen rule gained $612.45 on 415 simulated MES trades from January 2025 through December 11, 2026, starting from $30,000. It lost $425.05 with one additional tick of slippage per fill. No candidate qualified in validation. An earlier version of this research had already examined those years.

[Interactive review](artifacts/model4/report.html) · [Performance and two trade examples](docs/m4-results.md) · [Run or verify](docs/m4-run.md) · [Original evaluation plan](docs/m4-plan.md) · [Decision record](docs/m4-selection.json)

The detector watches for contact with a known level, then checks rejection, breakout and retest conditions between minute closes. The richer model uses 199 features, including price action, earlier visits, volume, volatility, related markets and available options data. In the final run the combined rule took only breakouts with protective stops and timed exits. The [direction study](docs/m4-followthrough.md) and [forecast comparison](docs/m4-forecasts.md) explain why the broader model still struggled.

[Level tests](docs/m4-touch.md) · [Context](docs/m4-context.md) · [External data](docs/m4-data.md) · [Exits](docs/m4-exits.md) · [Machine learning](docs/m4-learner.md) · [Historical comparisons](docs/m4-challenge.md) · [Design debate](docs/m4-revision.md)

The Model 4 review package includes the offline report, model parameters, ledgers and verifier. Raw data and private research caches are excluded. The source checkout alone does not include generated reports. Older studies below use separate report packages.

# Model 3 • S&P 500 level reactions

**Research prototype. Keep trading disabled.** The system observes ES and simulates one MES. The positive-profit rule never entered. A rank-only comparison averaged 2.51 trades per scheduled day and lost USD 18,645.75 after costs from January 2021 through December 11, 2026. No broker connection is needed.

[Interactive review](artifacts/model3/report.html) · [Two worked examples](docs/m3-examples.md) · [Results](docs/m3-results.md) · [Why it lost](docs/m3-diagnosis.md) · [Reproduction and verification](docs/m3-run.md)

[How levels compete](docs/m3-levels.md) · [Prior reactions](docs/m3-reaction.md) · [Exit design](docs/m3-exits.md) · [Model math](docs/m3-fit.md) · [Research](docs/m3-research.md) · [Protocol](docs/m3-protocol.md)

The engine can process a fresh mark each second and never creates prices for missing seconds. The main history consists of irregular ES snapshots, usually about three seconds apart. A [separate minute check](docs/m3-minute.md) starts in May 2019. A short [ES and MES one-second sample](docs/m3-sources.md) checks the proxy. Volume and unsigned SPY option levels have limited coverage. Historical funding, taxes and real order-book fills are outside this simulation.

The private research package includes the generated Model 3 review. The source repository excludes generated artifacts, market data and account credentials. The older studies below are independent.

# Model 2 • S&P 500 futures

**Research only. Keep it offline.** The cost-filtered model stayed flat. The separate active simulation averaged 1.98 trades per scheduled day and lost USD 5,516.23 after costs from January 2, 2025 through December 11, 2026. No orders are routed.

[Open the interactive review](artifacts/model2/report.html) · [Results and design iterations](docs/m2-results.md) · [Run or verify](docs/m2-run.md) · [Level recognition](docs/m2-price.md) · [Model math](docs/m2-fit.md) · [Test plan](docs/m2-protocol.md)

Select **Active research** to browse 959 simulated trades. Open **Why this signal?** to inspect the directional prediction and entry criterion. The one-second clock can accept fresh observations every second. The historical ES snapshots usually arrived every three seconds. All reported trading results use simulated one-contract MES economics.

The private Model 2 package includes the report, 15 fitted models, 57,859 setups, ledgers, a sample session and an offline verifier. From the extracted directory, run the command below with Python 3.11 or later.

```sh
python3 -m quant.m2_verify artifacts/model2
```

The following older studies have separate results and assumptions. They are excluded from the Model 2 decision process.

# SPY Model 1

**Keep this model offline.** The January 2, 2020 through December 16, 2026 walk-forward test lost USD 384.32 after costs on 180 simulated trades of 100 shares. Two additional price sources failed to confirm four profitable exits. The project has no order-routing path.

[Open the offline model review](artifacts/v1-feed/report.html) · [Results and reproduction](docs/v1-results.md) · [Design](docs/v1-protocol.md) · [Research sources](docs/v1-research.md) · [Replay a local recording](docs/v1-watch.md)

The model compares long and short entries, volatility-scaled stops and targets, a timed exit and staying flat. It uses completed one-minute bars during full US core sessions. Options features include lagged unsigned gamma and changes in strike concentration. Only 17 of 240 full sessions in 2026 had usable options context. The chart model runs alone when options data are unavailable.

The private ZIP contains the fitted models, decision history, trade replays and feed comparisons. Raw market archives are excluded. From the extracted directory, verify the main results offline with Python 3.11 or later.

```sh
python3 -m quant.v1_verify artifacts/model1
```

# Earlier SPY research prototype

This local project tests short-horizon SPY signals and records read-only IBKR paper data. **Stay flat.** No strategy earned a deployment recommendation. There is no order-routing path.

[Open the interactive review](artifacts/spy/report.html) in the private ZIP or read the [results and reproducibility guide](docs/sp-results.md). The report works offline. It includes gamma wall playback, annotated sweep and retest candles, a one-minute forecast using ES and NQ futures and contributions to every simulated trade. All amounts are USD. SPY studies use full US core sessions.

| 2023–25, simulated 100 shares | Test trades | Net after costs | Main limitation |
| --- | ---: | ---: | --- |
| [Prior range sweep and retest](docs/sp-protocol.md) | 8 | +136.28 | Too few examples |
| [Three-minute gamma forecast](docs/sp-gamma-protocol.md) | 16 | +1,409.84 | −239.89 without April 7, 2025 |
| [Combined one-minute forecast](docs/sp-seconds-protocol.md) | 28 | +720.91 | −345.30 without that same day |

These are separate simulations on overlapping dates. Neither options model established a reliable improvement. The one-minute study is exploratory. Estimates use last prices and assumed friction. A broker order could fill very differently.

## Inspect or rebuild SPY

The private ZIP contains the report, model parameters, per-decision forecasts and ledgers under `artifacts/spy/`. They are excluded from Git along with raw data. With Python 3.11 or later, run the following from the extracted project root to check the results without an account, network access or third-party packages.

```sh
python3 -m quant.sp_verify artifacts/spy
```

To reproduce the studies, install the extras, obtain the five inputs specified in the [results guide](docs/sp-results.md#reproduce-or-inspect) and choose a new output directory. The local research workspace already has those files.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[research,ibkr]"
python -m unittest discover -s tests -q
python -m quant.sp500 --data data --out runs/spy
```

For Canada, read the [instrument and permissions guide](docs/sp-markets.md). The [paper recorder](docs/spy-ibkr.md), [sweep monitor](docs/sp-monitor.md), [option collector](docs/spy-options-ibkr.md) and [wall comparison](docs/sp-wall.md) support prospective observation. The [quote checker](docs/sp-quote-check.md) consumes historical consolidated quotes. The combined forecasts run offline on the research inputs. No live broker session was tested. Keep credentials in TWS or IB Gateway.

---


# Earlier MNQ research

A Python prototype for testing fast Nasdaq-100 futures strategies. It can receive Interactive Brokers quotes, simulate one Micro E-mini Nasdaq-100 contract, replay recordings and generate offline interactive reports. **There is no broker order path.** The broker adapter requires a read-only local paper session. Every order and fill lives in the simulator.

**Decision for this version — stay flat.** No tested strategy earned a recommendation for further deployment. The order-book strategy still needs genuine MNQ bid/ask history. The [research review](docs/results.md) explains the decisions and links to the data. In the downloadable package, open [review.html](artifacts/review.html) in a browser for the interactive version. Research artifacts and market data are excluded from Git.

## Try it without an account

Use Python 3.11 or later with an IANA time zone database. Python 3.12 was tested. From the project root on macOS or Linux, run the following.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m quant demo --out runs/demo
python -m quant replay runs/demo/quotes.csv --sessions examples/sessions.csv --out runs/replay
python -m unittest discover -s tests -q
```

In Windows PowerShell, use `py -3.12 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the first two lines. Open `runs/demo/report.html` to inspect a simulated trade. The synthetic tape uses artificial price drift and bid/ask sizes to exercise the software. Its P&L has no evidentiary value.

Every command takes a **new** output directory. Each run saves `results.json`, `trades.csv` and a self-contained `report.html`. Ledger prices are index points, times are UTC with offsets, sides are +1 long or −1 short and cash fields are integer USD cents. Chart drawdown uses closed trades. A missing quote never creates a fictional closing fill. Open risk is reported separately.

## Reproduce the research

Run `python -m pip install -e ".[research,ibkr]"` for the full environment. No brokerage login or network is needed to run the tests. The base install skips optional dependency checks. This workspace contains private inputs under `data/`. To rebuild them elsewhere, follow the linked provenance notes. Archives rotate and must match the recorded fingerprints for exact replication.

| Study | Input | What it measures |
| --- | --- | --- |
| [Seconds forecast](docs/seconds.md) | [NQ snapshots](docs/snapshots.md) | A gradient booster predicts a 60-second change. Three years follow training. MNQ costs are modeled on an NQ price proxy. |
| [Volume](docs/participation.md) | [MNQ outrights](docs/outrights.md) | Trade continuation after a high-volume move. Select one contract using the prior session. Timed exits avoid guessing intrabar order. |
| [Pilot](docs/protocol.md) | [One MNQ contract](docs/bars.md) | Compare a reversal rule and [ridge regression](docs/forecast.md) through chronological validation, then evaluate a 21-session holdout. |

```sh
python -m quant seconds data/nq.csv --out runs/forecast
python -m quant participation data/active.csv --out runs/participation
python -m quant pilot data/MNQ_Z26_1min_sample.csv --out runs/pilot
python tools/review.py runs
```

The last command assembles this version's review and checks its reference totals. The other commands support their documented input ranges. The seconds and participation studies run offline. They have separate input requirements from the bid/ask event loop.

## Simulate on a quote stream

1. Read the [Canadian broker and CME guide](docs/markets.md). Check the contract, permissions and trading calendar. MNQ normally trades from Sunday evening to Friday afternoon with daily breaks. It cannot trade continuously through every weekend or maintenance window.
2. For historical data, use the [Databento MBP-1 converter](docs/history.md) or record [IBKR BidAsk updates](docs/data.md). Both use the same [quote format and execution rules](docs/execution.md). Each file must describe one dated contract. Never upload credentials to this project.
3. For real-time simulation, use `python -m quant paper --help` and the [local setup](docs/data.md). Set verified session intervals, including holidays and expiry, and keep the API read-only. The simulator cannot see a TWS session on a different machine. A new run resets local risk history. Treat each run independently.
4. To stop the paper process, press Ctrl+C or create the file `STOP` inside its run directory. Review unresolved positions before counting results.

The demo and quote replay default to the **book** strategy. The optional minute strategies are `--strategy reversal` and `--strategy ridge --forecast runs/pilot/forecast.json`. For a ridge replay, use only data after the model's training period. Real-time minute signals use quote midpoints, while the pilot used last trades. Results can differ.

## Code map

- `quant/engine.py`, `model.py`, `signals.py` handle simulated orders, controls and signals.
- `quant/ibkr.py`, `paper.py`, `databento.py` and `quotes.py` capture and validate market data.
- `quant/seconds.py`, `diagnostics.py`, `participation.py`, `bars.py` and `research.py` contain the historical studies and statistical checks.
- `quant/output.py` and `report.html` produce portable, network-free reports.
- `tests/` covers data quality, time zones, chronology, execution, accounting, model fitting and offline broker behavior.

The controls, one-contract size and dollar thresholds are experiment settings. They are independent of your savings, account permissions and margin limits. Futures are leveraged. Slippage, large moves and outages can exceed any modeled loss threshold.
